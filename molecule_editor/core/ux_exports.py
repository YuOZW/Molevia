from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Iterable, Sequence

from molecule_editor.core.measurements import angle_deg, dihedral_deg, distance
from molecule_editor.core.models import Molecule
from molecule_editor.core.molecule_io import molecule_summary_text
from molecule_editor.core.overlay import overlay_rmsd_table
from molecule_editor.core.documents import document_kind_for_molecule, DocumentKind


def _csv_text(rows: Iterable[Sequence[object]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    for row in rows:
        writer.writerow(list(row))
    return buf.getvalue()


def molecule_report_text(mol: Molecule | None) -> str:
    if mol is None:
        return "No molecule is loaded.\n"
    kind = document_kind_for_molecule(mol)
    lines: list[str] = []
    lines.append("Molevia report")
    lines.append(f"Generated: {datetime.now().isoformat(timespec='seconds')}")
    lines.append("")
    lines.append(molecule_summary_text(mol).rstrip())

    calc_overview = mol.metadata.get("calculation_overview") or {}
    if calc_overview:
        lines.append("")
        lines.append("Calculation overview")
        for key in sorted(calc_overview):
            lines.append(f"  {key}: {calc_overview.get(key)}")

    if kind == DocumentKind.CRYSTAL:
        crystal_summary = mol.metadata.get("crystal_summary") or {}
        metadata = crystal_summary.get("metadata") or {}
        if metadata:
            lines.append("")
            lines.append("CIF metadata")
            for key in sorted(metadata):
                value = metadata.get(key)
                if isinstance(value, (str, int, float, bool)) or value is None:
                    lines.append(f"  {key}: {value}")
        warnings = crystal_summary.get("read_warnings") or metadata.get("read_warnings") or []
        if warnings:
            lines.append("")
            lines.append("CIF warnings")
            for item in warnings:
                if isinstance(item, dict):
                    lines.append(f"  - [{item.get('severity', 'warning')}] {item.get('message', item.get('code', ''))}")
                else:
                    lines.append(f"  - {item}")

    if kind == DocumentKind.OVERLAY:
        lines.append("")
        lines.append("Overlay RMSD")
        lines.append(overlay_rmsd_table(mol).rstrip())

    return "\n".join(lines).rstrip() + "\n"


def atoms_csv_text(mol: Molecule | None) -> str:
    rows: list[Sequence[object]] = [["index", "element", "x_A", "y_A", "z_A", "charge"]]
    if mol is not None:
        for idx, atom in enumerate(mol.atoms, start=1):
            rows.append([idx, atom.symbol, f"{atom.x:.10g}", f"{atom.y:.10g}", f"{atom.z:.10g}", f"{atom.charge:.10g}"])
    return _csv_text(rows)


def bonds_csv_text(mol: Molecule | None) -> str:
    rows: list[Sequence[object]] = [["index", "atom_i", "atom_j", "order", "length_A"]]
    if mol is not None:
        for idx, bond in enumerate(mol.bonds, start=1):
            length = ""
            if 0 <= bond.i < len(mol.atoms) and 0 <= bond.j < len(mol.atoms):
                length = f"{distance(mol.atoms[bond.i], mol.atoms[bond.j]):.10g}"
            rows.append([idx, bond.i + 1, bond.j + 1, bond.order, length])
    return _csv_text(rows)


def selected_measurements_csv_text(mol: Molecule | None, selected_indices: Sequence[int]) -> str:
    rows: list[Sequence[object]] = [["selection", "atom_indices", "measurement", "value", "unit"]]
    if mol is None:
        return _csv_text(rows)
    indices = [int(i) for i in selected_indices if 0 <= int(i) < len(mol.atoms)]
    atoms = [mol.atoms[i] for i in indices]
    atom_text = " ".join(str(i + 1) for i in indices)
    if len(atoms) == 2:
        rows.append(["selected", atom_text, "distance", f"{distance(atoms[0], atoms[1]):.10g}", "A"])
    elif len(atoms) == 3:
        rows.append(["selected", atom_text, "angle", f"{angle_deg(atoms[0], atoms[1], atoms[2]):.10g}", "deg"])
    elif len(atoms) == 4:
        rows.append(["selected", atom_text, "dihedral", f"{dihedral_deg(atoms[0], atoms[1], atoms[2], atoms[3]):.10g}", "deg"])
    else:
        rows.append(["selected", atom_text, "atom_count", len(atoms), ""])
    return _csv_text(rows)


def crystal_interactions_csv_text(interactions: Sequence[dict]) -> str:
    rows: list[Sequence[object]] = [[
        "index", "type", "atom_i", "atom_j", "atom_k", "distance_A", "angle_deg", "description"
    ]]
    for idx, item in enumerate(interactions, start=1):
        rows.append([
            idx,
            item.get("type", ""),
            _one_based(item.get("i", item.get("donor", item.get("atom_i", ""))), allow_blank=True),
            _one_based(item.get("j", item.get("acceptor", item.get("atom_j", ""))), allow_blank=True),
            _one_based(item.get("k", item.get("hydrogen", item.get("atom_k", ""))), allow_blank=True),
            _fmt_float(item.get("distance", item.get("distance_A", item.get("d", ""))), 8),
            _fmt_float(item.get("angle", item.get("angle_deg", "")), 8),
            item.get("label", item.get("description", "")),
        ])
    return _csv_text(rows)


def overlay_rmsd_csv_text(mol: Molecule | None) -> str:
    rows: list[Sequence[object]] = [["pair", "reference", "mobile", "rmsd_A", "atom_count"]]
    if mol is None:
        return _csv_text(rows)
    results = mol.metadata.get("overlay_pair_results") or []
    for idx, result in enumerate(results, start=1):
        rows.append([
            idx,
            result.get("reference", result.get("reference_name", "")),
            result.get("mobile", result.get("mobile_name", "")),
            _fmt_float(result.get("rmsd", result.get("rmsd_A", "")), 8),
            result.get("atom_count", result.get("n_atoms", "")),
        ])
    if len(rows) == 1 and mol.metadata.get("overlay_document"):
        text = overlay_rmsd_table(mol).splitlines()
        for line in text:
            rows.append(["text", line, "", "", ""])
    return _csv_text(rows)


def user_manual_text() -> str:
    """Compatibility wrapper around the canonical user manual Markdown."""
    from molecule_editor.core.help_topics import read_help_topic
    return read_help_topic("user_manual")


def shortcuts_text() -> str:
    """Compatibility wrapper around the canonical shortcuts Markdown."""
    from molecule_editor.core.help_topics import read_help_topic
    return read_help_topic("keyboard_shortcuts")


def _fmt_float(value: object, digits: int) -> str:
    try:
        return f"{float(value):.{digits}g}"
    except Exception:
        return "" if value is None else str(value)


def _one_based(value: object, allow_blank: bool = False) -> object:
    if value in {None, ""} and allow_blank:
        return ""
    try:
        return int(value) + 1
    except Exception:
        return value
