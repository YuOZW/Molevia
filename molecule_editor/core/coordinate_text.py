from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from molecule_editor.core.models import Molecule, normalize_bond_order
from molecule_editor.core.molecule_io import molecule_to_xyz_text


@dataclass(frozen=True)
class CoordinateTextFormat:
    key: str
    label: str


COORDINATE_TEXT_FORMATS: tuple[CoordinateTextFormat, ...] = (
    CoordinateTextFormat("xyz", "XYZ"),
    CoordinateTextFormat("gaussian", "Gaussian input"),
    CoordinateTextFormat("pdb", "PDB"),
    CoordinateTextFormat("mol", "MOL V2000"),
    CoordinateTextFormat("sdf", "SDF"),
    CoordinateTextFormat("mol2", "MOL2"),
    CoordinateTextFormat("cif", "CIF"),
)

_COORDINATE_TEXT_FORMAT_LABELS = {fmt.key: fmt.label for fmt in COORDINATE_TEXT_FORMATS}


def normalize_coordinate_text_format(fmt: str | None) -> str:
    key = str(fmt or "xyz").strip().lower().replace(" ", "_")
    aliases = {
        "gjf": "gaussian",
        "com": "gaussian",
        "gaussian_input": "gaussian",
        "mol_v2000": "mol",
        "mdl": "mol",
        "mdl_mol": "mol",
        "sybyl_mol2": "mol2",
    }
    key = aliases.get(key, key)
    if key not in _COORDINATE_TEXT_FORMAT_LABELS:
        return "xyz"
    return key


def coordinate_text_format_label(fmt: str | None) -> str:
    return _COORDINATE_TEXT_FORMAT_LABELS[normalize_coordinate_text_format(fmt)]


def _safe_title(mol: Molecule) -> str:
    metadata = getattr(mol, "metadata", {}) or {}
    value = metadata.get("coordinate_title") or metadata.get("display_title") or mol.comment or mol.name or "molecule"
    return str(value).strip().replace("\r", " ").replace("\n", " ") or "molecule"


def _symbol_counts(mol: Molecule) -> dict[str, int]:
    counts: dict[str, int] = {}
    return_counts: dict[str, int] = {}
    for atom in mol.atoms:
        sym = str(atom.symbol or "X")
        counts[sym] = counts.get(sym, 0) + 1
        return_counts[sym] = counts[sym]
    return return_counts


def _pdb_atom_name(symbol: str, index: int) -> str:
    text = f"{symbol}{index}"[:4]
    return text.rjust(4) if len(symbol) == 1 else text.ljust(4)


def molecule_to_pdb_text(mol: Molecule) -> str:
    lines: list[str] = []
    counts: dict[str, int] = {}
    for i, atom in enumerate(mol.atoms, start=1):
        sym = str(atom.symbol or "X")[:2]
        counts[sym] = counts.get(sym, 0) + 1
        atom_name = _pdb_atom_name(sym, counts[sym])
        lines.append(
            f"HETATM{i:5d} {atom_name} MOL A   1    "
            f"{atom.x:8.3f}{atom.y:8.3f}{atom.z:8.3f}  1.00  0.00          {sym:>2s}"
        )
    lines.append("END")
    return "\n".join(lines) + "\n"


def molecule_to_gaussian_input_text(mol: Molecule) -> str:
    title = _safe_title(mol)
    lines = ["%chk=molecule.chk", "#p hf/3-21g", "", title, "", "0 1"]
    for atom in mol.atoms:
        lines.append(f"{atom.symbol:<2s} {atom.x:16.8f} {atom.y:16.8f} {atom.z:16.8f}")
    lines.extend(["", ""])
    return "\n".join(lines)


def molecule_to_mol_text(mol: Molecule, *, sdf: bool = False) -> str:
    name = str(mol.name or "molecule")[:80]
    lines = [
        name,
        "Molevia coordinate text",
        "",
        f"{len(mol.atoms):3d}{len(mol.bonds):3d}  0  0  0  0            999 V2000",
    ]
    for atom in mol.atoms:
        lines.append(f"{atom.x:10.4f}{atom.y:10.4f}{atom.z:10.4f} {atom.symbol:<3s} 0  0  0  0  0  0  0  0  0  0  0  0")
    for bond in mol.bonds:
        lines.append(f"{bond.i + 1:3d}{bond.j + 1:3d}{normalize_bond_order(bond.order):3d}  0  0  0  0")
    lines.append("M  END")
    if sdf:
        lines.append("$$$$")
    return "\n".join(lines) + "\n"


def molecule_to_mol2_text(mol: Molecule) -> str:
    lines = [
        "@<TRIPOS>MOLECULE",
        str(mol.name or "molecule"),
        f"{len(mol.atoms)} {len(mol.bonds)} 0 0 0",
        "SMALL",
        "NO_CHARGES",
        "",
        "@<TRIPOS>ATOM",
    ]
    counts: dict[str, int] = {}
    atom_props = (getattr(mol, "metadata", {}) or {}).get("atom_properties") or []
    for i, atom in enumerate(mol.atoms, start=1):
        sym = str(atom.symbol or "X")
        counts[sym] = counts.get(sym, 0) + 1
        atom_name = f"{sym}{counts[sym]}"
        props = atom_props[i - 1] if i - 1 < len(atom_props) and isinstance(atom_props[i - 1], dict) else {}
        atom_type = str(props.get("mol2_atom_type") or sym)
        lines.append(f"{i:7d} {atom_name:<8s} {atom.x:12.6f} {atom.y:12.6f} {atom.z:12.6f} {atom_type:<8s} 1 MOL 0.0000")
    if mol.bonds:
        lines.append("@<TRIPOS>BOND")
        for i, bond in enumerate(mol.bonds, start=1):
            order = normalize_bond_order(bond.order)
            bond_type = "ar" if order == 4 else str(order)
            lines.append(f"{i:6d} {bond.i + 1:4d} {bond.j + 1:4d} {bond_type}")
    return "\n".join(lines) + "\n"


def molecule_to_cif_text(mol: Molecule) -> str:
    lines = [
        "data_molecule",
        "_cell_length_a    100.0",
        "_cell_length_b    100.0",
        "_cell_length_c    100.0",
        "_cell_angle_alpha 90",
        "_cell_angle_beta  90",
        "_cell_angle_gamma 90",
        "loop_",
        "_atom_site_label",
        "_atom_site_type_symbol",
        "_atom_site_Cartn_x",
        "_atom_site_Cartn_y",
        "_atom_site_Cartn_z",
    ]
    counts: dict[str, int] = {}
    for atom in mol.atoms:
        sym = str(atom.symbol or "X")
        counts[sym] = counts.get(sym, 0) + 1
        lines.append(f"{sym}{counts[sym]} {sym} {atom.x:.8f} {atom.y:.8f} {atom.z:.8f}")
    return "\n".join(lines) + "\n"


def molecule_to_coordinate_text(mol: Molecule, fmt: str | None = "xyz") -> str:
    key = normalize_coordinate_text_format(fmt)
    if key == "xyz":
        return molecule_to_xyz_text(mol)
    if key == "gaussian":
        return molecule_to_gaussian_input_text(mol)
    if key == "pdb":
        return molecule_to_pdb_text(mol)
    if key == "mol":
        return molecule_to_mol_text(mol, sdf=False)
    if key == "sdf":
        return molecule_to_mol_text(mol, sdf=True)
    if key == "mol2":
        return molecule_to_mol2_text(mol)
    if key == "cif":
        return molecule_to_cif_text(mol)
    return molecule_to_xyz_text(mol)
