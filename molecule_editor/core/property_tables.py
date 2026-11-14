from __future__ import annotations

"""Calculation property tables and lightweight 3D-sync helpers.

The helpers in this module are deliberately Qt/VTK-free.  GUI widgets can use
``atom_index`` (zero-based) and ``orbital_index`` columns to synchronize table
row selection with the molecule view without duplicating parser-specific
metadata handling.
"""

from dataclasses import dataclass
import csv
import io
import math
from typing import Any, Mapping, Optional, Sequence

from molecule_editor.core.models import Molecule


@dataclass(frozen=True)
class TableColumn:
    key: str
    title: str


@dataclass(frozen=True)
class TableData:
    title: str
    columns: tuple[TableColumn, ...]
    rows: tuple[dict[str, Any], ...]

HARTREE_TO_EV = 27.211386245988


def table_csv(table: TableData) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([c.title for c in table.columns])
    for row in table.rows:
        writer.writerow([row.get(c.key, "") for c in table.columns])
    return out.getvalue()


@dataclass(frozen=True)
class DipoleVector:
    x: float
    y: float
    z: float
    magnitude: float
    unit: str = "Debye"

    @property
    def vector(self) -> tuple[float, float, float]:
        return (self.x, self.y, self.z)


def _finite_float(value: Any) -> Optional[float]:
    try:
        out = float(value)
    except Exception:
        return None
    return out if math.isfinite(out) else None


def _int_or_none(value: Any) -> Optional[int]:
    try:
        return int(value)
    except Exception:
        return None


def _mapping_sequence(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [dict(v) for v in value if isinstance(v, Mapping)]
    return []


def _orbital_records(mol: Molecule) -> list[dict[str, Any]]:
    analysis = mol.metadata.get("orbital_analysis")
    if analysis is None:
        analysis = {}
    if getattr(analysis, "molevia_lazy_dict", False) and not getattr(analysis, "is_resolved", False):
        # Property table construction is also used by side-summary refreshes.
        # Do not materialize Gaussian MO payloads here; explicit MO detail views
        # call resolve_gaussian_detail_payload() before table construction.
        return []
    if isinstance(analysis, Mapping) and analysis.get("orbitals"):
        return _mapping_sequence(analysis.get("orbitals"))
    fchk = mol.metadata.get("fchk") or {}
    if isinstance(fchk, Mapping):
        return _mapping_sequence(fchk.get("orbitals"))
    result = mol.metadata.get("calculation_result") or {}
    if isinstance(result, Mapping):
        return _mapping_sequence(result.get("orbitals"))
    return []


def _orbital_energy_ev(record: Mapping[str, Any]) -> Optional[float]:
    ev = _finite_float(record.get("energy_ev"))
    if ev is not None:
        return ev
    hartree = _finite_float(record.get("energy_hartree"))
    if hartree is not None:
        return hartree * HARTREE_TO_EV
    return None


def _frontier_labels(records: Sequence[Mapping[str, Any]]) -> dict[int, str]:
    occupied: list[tuple[float, int]] = []
    virtual: list[tuple[float, int]] = []
    for row_index, rec in enumerate(records):
        energy = _orbital_energy_ev(rec)
        occ = _finite_float(rec.get("occupation"))
        if energy is None:
            # Fall back to index ordering only when energies are unavailable.
            energy = float(row_index)
        if occ is not None and occ > 1.0e-8:
            occupied.append((energy, row_index))
        elif occ is not None:
            virtual.append((energy, row_index))
    labels: dict[int, str] = {}
    if occupied:
        _energy, homo_row = max(occupied, key=lambda item: (item[0], item[1]))
        labels[homo_row] = "HOMO"
    if virtual:
        _energy, lumo_row = min(virtual, key=lambda item: (item[0], item[1]))
        labels[lumo_row] = "LUMO"
    return labels


def orbital_energy_table_from_molecule(mol: Molecule) -> TableData:
    records = _orbital_records(mol)
    frontier = _frontier_labels(records)
    rows: list[dict[str, Any]] = []
    for row_index, rec in enumerate(records):
        idx = _int_or_none(rec.get("index"))
        if idx is None:
            idx = row_index + 1
        energy_ev = _orbital_energy_ev(rec)
        energy_h = _finite_float(rec.get("energy_hartree"))
        if energy_h is None and energy_ev is not None:
            energy_h = energy_ev / HARTREE_TO_EV
        rows.append(
            {
                "index": idx,
                "orbital_index": idx,
                "energy_ev": energy_ev,
                "energy_hartree": energy_h,
                "occupation": _finite_float(rec.get("occupation")),
                "spin": rec.get("spin", ""),
                "symmetry": rec.get("symmetry", ""),
                "frontier": frontier.get(row_index, ""),
            }
        )
    return TableData(
        title="MO energy table",
        columns=(
            TableColumn("index", "index"),
            TableColumn("orbital_index", "orbital_index"),
            TableColumn("energy_ev", "Energy / eV"),
            TableColumn("energy_hartree", "Energy / Eh"),
            TableColumn("occupation", "Occupation"),
            TableColumn("spin", "Spin"),
            TableColumn("symmetry", "Symmetry"),
            TableColumn("frontier", "Frontier"),
        ),
        rows=tuple(rows),
    )


_CHARGE_POPULATION_LABELS = {
    "Mulliken": "Mulliken charges",
    "NPA": "NPA charges",
    "ESP": "ESP charges",
    "APT": "APT charges",
}
_CHARGE_POPULATION_PRIORITY = ("Mulliken", "NPA", "ESP", "APT")


def _normalized_charge_populations(mol: Molecule) -> dict[str, list[float]]:
    fchk = mol.metadata.get("fchk") or {}
    if isinstance(fchk, Mapping) and fchk.get("charge_populations_pending"):
        # beta 1.2.39: real Gaussian FCHK files may place charge populations
        # after the MO-coefficient barrier. Resolve the complete small charge
        # set only when a charge table is explicitly requested.
        try:
            from molecule_editor.core.fchk import resolve_fchk_charge_populations

            resolve_fchk_charge_populations(mol)
            fchk = mol.metadata.get("fchk") or {}
        except Exception:
            # Keep property-table generation resilient; the FCHK reader's lazy
            # diagnostics remain responsible for reporting malformed deferred
            # fields to explicit analysis callers.
            pass

    raw = mol.metadata.get("charge_populations")
    if not isinstance(raw, Mapping) and isinstance(fchk, Mapping):
        raw = fchk.get("charge_populations")

    populations: dict[str, list[float]] = {}
    if isinstance(raw, Mapping):
        for kind, values in raw.items():
            if not isinstance(values, Sequence) or isinstance(values, (str, bytes, bytearray)):
                continue
            try:
                converted = [float(value) for value in values]
            except Exception:
                continue
            if converted:
                populations[str(kind)] = converted

    # Backward compatibility for pre-1.2.40 producers that expose only one
    # legacy list. Do not overwrite an explicitly parsed population.
    legacy = mol.metadata.get("mulliken_charges")
    if (
        not populations
        and isinstance(legacy, Sequence)
        and not isinstance(legacy, (str, bytes, bytearray))
        and legacy
    ):
        try:
            populations["Mulliken"] = [float(value) for value in legacy]
        except Exception:
            pass
    if not populations and isinstance(fchk, Mapping):
        legacy_fchk = fchk.get("atomic_charges")
        if isinstance(legacy_fchk, Sequence) and not isinstance(legacy_fchk, (str, bytes, bytearray)) and legacy_fchk:
            label = str(fchk.get("charge_population_label") or "").upper()
            kind = next((name for name in _CHARGE_POPULATION_PRIORITY if name.upper() in label), "Mulliken")
            try:
                populations[kind] = [float(value) for value in legacy_fchk]
            except Exception:
                pass
    return populations


def charge_population_kinds(mol: Molecule) -> tuple[str, ...]:
    populations = _normalized_charge_populations(mol)
    ordered = [kind for kind in _CHARGE_POPULATION_PRIORITY if kind in populations]
    ordered.extend(kind for kind in populations if kind not in ordered)
    return tuple(ordered)


def _charge_population_label(kind: str) -> str:
    return _CHARGE_POPULATION_LABELS.get(str(kind), f"{kind} charges" if kind else "Atomic charges")


def _charge_population_summary(values: Sequence[float], label: str) -> str:
    if not values:
        return f"{label or 'Atomic charges'} は検出されませんでした。"
    lines = [label or "Atomic charges", "", f"{'Atom':>5s}  {'Charge':>12s}"]
    for index, value in enumerate(values, start=1):
        lines.append(f"{index:5d}  {float(value):12.6f}")
    return "\n".join(lines).rstrip()


def _selected_charge_population(mol: Molecule, requested_kind: str | None = None) -> tuple[str, list[float]]:
    populations = _normalized_charge_populations(mol)
    if not populations:
        return "", []
    candidate = str(requested_kind or mol.metadata.get("charge_population_kind") or "")
    if candidate in populations:
        return candidate, list(populations[candidate])
    for kind in _CHARGE_POPULATION_PRIORITY:
        if kind in populations:
            return kind, list(populations[kind])
    kind = next(iter(populations))
    return kind, list(populations[kind])


def select_charge_population(mol: Molecule, kind: str) -> list[float]:
    selected_kind, values = _selected_charge_population(mol, requested_kind=kind)
    if selected_kind != str(kind) or not values:
        return []
    label = _charge_population_label(selected_kind)
    mol.metadata["charge_population_kind"] = selected_kind
    mol.metadata["charge_population_label"] = label
    mol.metadata["charge_population_summary"] = _charge_population_summary(values, label)
    fchk = mol.metadata.get("fchk") or {}
    if isinstance(fchk, dict):
        fchk["charge_population_kind"] = selected_kind
        fchk["charge_population_label"] = label
        fchk["atomic_charges"] = list(values)
        fchk["charge_population_summary"] = mol.metadata["charge_population_summary"]
    for index, atom in enumerate(mol.atoms):
        if index < len(values):
            atom.charge = float(values[index])
    return values


def _charge_values(mol: Molecule, population_kind: str | None = None) -> tuple[str, list[Any]]:
    kind, values = _selected_charge_population(mol, requested_kind=population_kind)
    if values:
        return kind, list(values)
    result = mol.metadata.get("calculation_result") or {}
    if isinstance(result, Mapping):
        charges = result.get("charges")
        if isinstance(charges, Sequence):
            values = []
            for row in charges:
                if isinstance(row, Mapping):
                    values.append(row.get("charge"))
            if values:
                return str(mol.metadata.get("charge_population_kind") or "Mulliken"), values
    return "", []


def charge_table_from_molecule(mol: Molecule, population_kind: str | None = None) -> TableData:
    kind, charges = _charge_values(mol, population_kind=population_kind)
    label = _charge_population_label(kind) if kind else (mol.metadata.get("charge_population_label") or "Mulliken")
    rows: list[dict[str, Any]] = []
    for zero_index, atom in enumerate(mol.atoms):
        charge = charges[zero_index] if zero_index < len(charges) else getattr(atom, "charge", None)
        rows.append(
            {
                "index": zero_index + 1,
                "atom_index": zero_index,
                "element": atom.symbol,
                "charge": _finite_float(charge),
                "kind": label,
            }
        )
    return TableData(
        title="Atomic charges",
        columns=(
            TableColumn("index", "index"),
            TableColumn("atom_index", "atom_index"),
            TableColumn("element", "Element"),
            TableColumn("charge", "Charge"),
            TableColumn("kind", "Kind"),
        ),
        rows=tuple(rows),
    )


def nmr_table_from_molecule(mol: Molecule) -> TableData:
    rows: list[dict[str, Any]] = []
    for row_no, item in enumerate(_mapping_sequence(mol.metadata.get("nmr_shieldings")), start=1):
        one_based = _int_or_none(item.get("index")) or row_no
        zero_index = max(0, one_based - 1)
        element = item.get("element")
        if not element and 0 <= zero_index < len(mol.atoms):
            element = mol.atoms[zero_index].symbol
        rows.append(
            {
                "index": one_based,
                "atom_index": zero_index,
                "element": element or "",
                "isotropic": _finite_float(item.get("isotropic")),
                "anisotropy": _finite_float(item.get("anisotropy")),
                "source": item.get("source", "Gaussian"),
            }
        )
    return TableData(
        title="NMR shielding",
        columns=(
            TableColumn("index", "index"),
            TableColumn("atom_index", "atom_index"),
            TableColumn("element", "Element"),
            TableColumn("isotropic", "Isotropic"),
            TableColumn("anisotropy", "Anisotropy"),
            TableColumn("source", "Source"),
        ),
        rows=tuple(rows),
    )


def dipole_vector_from_molecule(mol: Molecule) -> Optional[DipoleVector]:
    moment = mol.metadata.get("dipole_moment_debye")
    if not isinstance(moment, Mapping):
        fchk = mol.metadata.get("fchk") or {}
        if isinstance(fchk, Mapping):
            moment = fchk.get("dipole_moment_debye")
    if not isinstance(moment, Mapping):
        result = mol.metadata.get("calculation_result") or {}
        if isinstance(result, Mapping):
            moment = result.get("dipole_debye")
    if not isinstance(moment, Mapping):
        return None
    x = _finite_float(moment.get("x"))
    y = _finite_float(moment.get("y"))
    z = _finite_float(moment.get("z"))
    if x is None or y is None or z is None:
        return None
    magnitude = _finite_float(moment.get("magnitude"))
    if magnitude is None:
        magnitude = math.sqrt(x * x + y * y + z * z)
    return DipoleVector(x=x, y=y, z=z, magnitude=magnitude)


def table_atom_index_for_row(table: TableData, row_index: int) -> Optional[int]:
    if not (0 <= int(row_index) < len(table.rows)):
        return None
    row = table.rows[int(row_index)]
    value = row.get("atom_index")
    if value is None:
        value = row.get("index")
        idx = _int_or_none(value)
        return None if idx is None else max(0, idx - 1)
    idx = _int_or_none(value)
    return idx if idx is not None and idx >= 0 else None


def table_orbital_index_for_row(table: TableData, row_index: int) -> Optional[int]:
    if not (0 <= int(row_index) < len(table.rows)):
        return None
    row = table.rows[int(row_index)]
    idx = _int_or_none(row.get("orbital_index") if row.get("orbital_index") is not None else row.get("index"))
    return idx if idx is not None else None


def apply_property_labels_from_table(mol: Molecule, table: TableData, *, value_key: str, label: str = "Property") -> int:
    values: list[str] = [""] * len(mol.atoms)
    count = 0
    for row_index, row in enumerate(table.rows):
        atom_index = table_atom_index_for_row(table, row_index)
        if atom_index is None or not (0 <= atom_index < len(values)):
            continue
        value = row.get(value_key)
        if value is None:
            continue
        if isinstance(value, float):
            text = f"{value:.4g}"
        else:
            text = str(value)
        values[atom_index] = text
        count += 1
    mol.metadata["property_label_values"] = values
    mol.metadata["property_label_title"] = str(label)
    return count


def property_tables_for_molecule(mol: Molecule) -> tuple[TableData, ...]:
    tables = [orbital_energy_table_from_molecule(mol), charge_table_from_molecule(mol), nmr_table_from_molecule(mol)]
    return tuple(table for table in tables if table.rows)


def property_tables_export_bundle(mol: Molecule) -> dict[str, str]:
    tables = {
        "mo_energy_table.csv": orbital_energy_table_from_molecule(mol),
        "atomic_charges.csv": charge_table_from_molecule(mol),
        "nmr_shielding.csv": nmr_table_from_molecule(mol),
    }
    return {name: table_csv(table) for name, table in tables.items() if table.rows}
