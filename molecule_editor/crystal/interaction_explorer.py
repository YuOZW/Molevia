from __future__ import annotations

"""Renderer-neutral crystal interaction table helpers for Molevia 1.1.88.

The low-level crystal detectors intentionally return lightweight dictionaries so
old overlay and report code can keep working.  This module is the small typed
layer used by the Mercury-like interaction explorer: it normalizes heterogeneous
contact records into table rows, builds selection/highlight plans for 3D
synchronization, and exports the visible table to CSV without depending on Qt or
VTK.
"""

from dataclasses import dataclass, field
import json
from typing import Any, Mapping, Sequence

from molecule_editor.core.models import Molecule


_KIND_LABELS: dict[str, str] = {
    "hbond": "H-bond",
    "short_contact": "Short contact",
    "halogen_bond": "Halogen bond",
    "pi_pi": "π–π",
    "ch_pi": "C-H···π",
    "custom_contact": "Custom contact",
    "motif": "Motif",
}


@dataclass(frozen=True)
class CrystalContactTableRow:
    """A stable, display-ready row in Crystal Interaction Explorer."""

    index: int
    kind: str
    display_type: str
    label: str
    atom_indices: tuple[int, ...] = ()
    line: tuple[int, int] | None = None
    distance: float | None = None
    angle: float | None = None
    intermolecular: bool = False
    elements: tuple[str, ...] = ()
    symmetry_code: str = ""
    measurement_label: str = ""
    source: str = ""
    status: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def atom_text(self) -> str:
        if self.elements and len(self.elements) == len(self.atom_indices):
            return ";".join(f"{elem}{idx + 1}" for elem, idx in zip(self.elements, self.atom_indices))
        return ";".join(str(idx + 1) for idx in self.atom_indices)

    def as_interaction(self) -> dict[str, Any]:
        data = dict(self.raw)
        data.setdefault("type", self.kind)
        data["label"] = self.measurement_label or self.label
        data["atoms"] = self.atom_indices
        if self.line is not None:
            data["line"] = self.line
        if self.distance is not None:
            data["distance"] = float(self.distance)
        if self.angle is not None:
            data["angle"] = float(self.angle)
        if self.symmetry_code:
            data["symmetry_code"] = self.symmetry_code
        data["display_type"] = self.display_type
        return data


def build_crystal_contact_table_rows(
    mol: Molecule | None,
    interactions: Sequence[Mapping[str, Any]],
) -> list[CrystalContactTableRow]:
    """Normalize raw interaction dictionaries into table rows.

    Supports hydrogen bonds, short contacts, halogen bonds, π–π, C-H···π, and
    user-defined custom contacts.  Unknown interaction kinds are preserved so
    custom detectors can still appear in the table.
    """

    return [_row_from_interaction(mol, index, item) for index, item in enumerate(interactions)]


def contact_rows_to_highlight_plan(
    mol: Molecule | None,
    rows: Sequence[CrystalContactTableRow],
    selected_rows: Sequence[int],
):
    """Build a renderer-neutral 3D highlight plan from visible table rows."""

    from molecule_editor.gui.crystal_contact_highlighter import ContactHighlightLayerState, build_contact_highlight_plan

    visible_interactions = [row.as_interaction() for row in rows]
    return build_contact_highlight_plan(
        mol,
        visible_interactions,
        selected_rows,
        layer_state=ContactHighlightLayerState(show_labels=True, show_filtered=False),
    )


def contact_table_rows_to_csv(rows: Sequence[CrystalContactTableRow]) -> str:
    lines = ["index,type,display_type,label,distance,angle,intermolecular,atoms,elements,symmetry_code,source,status,reported_values,recalculated_values"]
    for row in rows:
        fields = [
            str(row.index + 1),
            row.kind,
            _csv(row.display_type),
            _csv(row.label),
            "" if row.distance is None else f"{float(row.distance):.6g}",
            "" if row.angle is None else f"{float(row.angle):.6g}",
            str(bool(row.intermolecular)),
            _csv(row.atom_text),
            _csv(";".join(row.elements)),
            _csv(row.symmetry_code),
            _csv(row.source),
            _csv(row.status),
            _csv(json.dumps(row.raw.get("reported_values", {}), ensure_ascii=False)),
            _csv(json.dumps(row.raw.get("recalculated_values", {}), ensure_ascii=False)),
        ]
        lines.append(",".join(fields))
    return "\n".join(lines) + "\n"


def interaction_type_label(kind: str) -> str:
    return _KIND_LABELS.get(str(kind), str(kind) or "contact")


def contact_row_for_interaction(mol: Molecule | None, item: Mapping[str, Any], *, index: int = 0) -> CrystalContactTableRow:
    return _row_from_interaction(mol, int(index), item)


def _row_from_interaction(mol: Molecule | None, index: int, item: Mapping[str, Any]) -> CrystalContactTableRow:
    raw = dict(item)
    kind = str(raw.get("type", "contact"))
    atoms = _interaction_atom_indices(raw)
    if not atoms:
        atoms = _ring_atom_indices(raw)
    atoms = _valid_unique_atoms(mol, atoms)
    line = _interaction_line(raw, atoms)
    elements = _elements_for_atoms(mol, atoms)
    distance = _float_or_none(_distance(raw))
    angle = _float_or_none(raw.get("angle"))
    symmetry = _symmetry_code(raw)
    display_type = interaction_type_label(kind)
    if raw.get("classification") == "donor_acceptor_proximity":
        display_type = "D···A proximity candidate"
    elif raw.get("source") == "geometry_candidate":
        display_type += " candidate"
    elif raw.get("source") == "cif_reported":
        display_type = "CIF " + display_type
    label = str(raw.get("label", "")) or _default_label(display_type, distance, angle)
    measurement = _measurement_label(display_type, label, distance, angle, symmetry)
    return CrystalContactTableRow(
        index=int(index),
        kind=kind,
        display_type=display_type,
        label=label,
        atom_indices=atoms,
        line=line,
        distance=distance,
        angle=angle,
        intermolecular=bool(raw.get("intermolecular", False)),
        elements=elements,
        symmetry_code=symmetry,
        measurement_label=measurement,
        source=str(raw.get("source", "")),
        status=str(raw.get("status", "")),
        raw=raw,
    )


def _distance(item: Mapping[str, Any]) -> Any:
    for key in ("distance", "h_a", "d_a", "centroid_distance"):
        value = item.get(key)
        if value is not None:
            return value
    return None


def _float_or_none(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def _interaction_atom_indices(item: Mapping[str, Any]) -> tuple[int, ...]:
    out: list[int] = []
    for key in ("atoms", "line"):
        value = item.get(key)
        if isinstance(value, (list, tuple)):
            _extend_indices(out, value)
    # C-H···π and related records often carry ring atoms separately.
    ring = item.get("ring")
    if isinstance(ring, (list, tuple)):
        _extend_indices(out, ring)
    return tuple(out)


def _ring_atom_indices(item: Mapping[str, Any]) -> tuple[int, ...]:
    out: list[int] = []
    rings = item.get("rings")
    if isinstance(rings, (list, tuple)):
        for ring in rings:
            if isinstance(ring, (list, tuple)):
                _extend_indices(out, ring)
    ring = item.get("ring")
    if isinstance(ring, (list, tuple)):
        _extend_indices(out, ring)
    return tuple(out)


def _extend_indices(out: list[int], values: Sequence[Any]) -> None:
    for value in values:
        try:
            iv = int(value)
        except Exception:
            continue
        if iv not in out:
            out.append(iv)


def _valid_unique_atoms(mol: Molecule | None, atoms: Sequence[int]) -> tuple[int, ...]:
    n = len(mol.atoms) if mol is not None else -1
    out: list[int] = []
    for atom in atoms:
        try:
            idx = int(atom)
        except Exception:
            continue
        if n >= 0 and not (0 <= idx < n):
            continue
        if idx not in out:
            out.append(idx)
    return tuple(out)


def _interaction_line(item: Mapping[str, Any], atoms: Sequence[int]) -> tuple[int, int] | None:
    value = item.get("line")
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        try:
            return int(value[0]), int(value[1])
        except Exception:
            pass
    if len(atoms) >= 2:
        return int(atoms[0]), int(atoms[-1])
    return None


def _elements_for_atoms(mol: Molecule | None, atoms: Sequence[int]) -> tuple[str, ...]:
    if mol is None:
        return ()
    out: list[str] = []
    for atom in atoms:
        if 0 <= int(atom) < len(mol.atoms):
            out.append(str(mol.atoms[int(atom)].symbol))
    return tuple(out)


def _symmetry_code(item: Mapping[str, Any]) -> str:
    codes: list[str] = []
    for key in ("symmetry_code", "symop_text", "site_symmetry", "symmetry"):
        _append_symmetry_value(codes, item.get(key))
    criteria = item.get("criteria")
    if isinstance(criteria, Mapping):
        for key in ("symmetry_code", "symop_text", "site_symmetry", "symmetry"):
            _append_symmetry_value(codes, criteria.get(key))
    return ";".join(codes)


def _append_symmetry_value(codes: list[str], value: Any) -> None:
    if value is None:
        return
    values = value if isinstance(value, (list, tuple, set)) else (value,)
    for raw in values:
        text = str(raw).strip()
        if text and text not in codes:
            codes.append(text)


def _default_label(display_type: str, distance: float | None, angle: float | None) -> str:
    parts = [display_type]
    if distance is not None:
        parts.append(f"{distance:.2f} Å")
    if angle is not None:
        parts.append(f"∠={angle:.1f}°")
    return " ".join(parts)


def _measurement_label(display_type: str, label: str, distance: float | None, angle: float | None, symmetry: str) -> str:
    parts = [display_type]
    if distance is not None:
        parts.append(f"d={distance:.2f} Å")
    if angle is not None:
        parts.append(f"∠={angle:.1f}°")
    if symmetry:
        parts.append(f"sym={symmetry}")
    if label and label not in parts:
        parts.append(str(label))
    return "  ".join(parts)


def _csv(text: str) -> str:
    return '"' + str(text).replace('"', '""') + '"'
