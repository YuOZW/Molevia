from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.molecule_io import (
    _ensure_atom_limit,
    normalized_symbol,
    read_cif,
    read_gaussian_input,
    read_mol,
    read_mol2,
    read_pdb,
    read_sdf_all,
    update_molecule_from_xyz_text,
)
from molecule_editor.core.coordinate_text import normalize_coordinate_text_format


@dataclass(frozen=True)
class ParsedCoordinateText:
    molecule: Molecule
    format_key: str
    label: str


class CoordinateTextParseError(ValueError):
    """Raised when coordinate text cannot be converted to a molecule."""


SUPPORTED_COORDINATE_TEXT_INPUT_FORMATS: tuple[str, ...] = (
    "XYZ",
    "Gaussian orientation table",
    "Gaussian input geometry",
    "PDB",
    "MOL V2000",
    "SDF",
    "MOL2",
    "CIF Cartesian",
    "一般座標行",
)


def supported_coordinate_text_input_formats() -> tuple[str, ...]:
    """Return user-facing coordinate text formats accepted by auto-parse."""

    return SUPPORTED_COORDINATE_TEXT_INPUT_FORMATS


def _supported_formats_message() -> str:
    return "対応形式: " + ", ".join(SUPPORTED_COORDINATE_TEXT_INPUT_FORMATS)


_FLOAT_RE = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][-+]?\d+)?")


def _to_float(value: str) -> float:
    return float(value.replace("D", "E").replace("d", "e"))


def _nonempty_lines(text: str) -> list[str]:
    return [line.rstrip("\r") for line in text.replace("\ufeff", "").splitlines() if line.strip()]


def _make_molecule(atoms: list[Atom], *, name: str, source_format: str, comment: str = "", bonds: list[Bond] | None = None) -> Molecule:
    _ensure_atom_limit(len(atoms))
    if not atoms:
        raise CoordinateTextParseError("座標テキストから原子座標を検出できませんでした。")
    mol = Molecule(name=name, path="__coordinate_text__", atoms=atoms, bonds=list(bonds or []), source_format=source_format, comment=comment)
    if not mol.bonds:
        from molecule_editor.core.bonds import infer_bonds
        from molecule_editor.core.bond_order_inference import mark_inferred_bond_connectivity

        infer_bonds(mol)
        mark_inferred_bond_connectivity(mol, source="coordinate_text")
    from molecule_editor.core.bond_order_inference import apply_auto_bond_order_inference

    apply_auto_bond_order_inference(mol)
    return mol


def _parse_xyz_text(text: str) -> Molecule:
    mol = Molecule(name="coordinate text", path="__coordinate_text__.xyz", atoms=[])
    update_molecule_from_xyz_text(mol, text)
    mol.name = "coordinate text"
    mol.path = "__coordinate_text__"
    mol.source_format = "xyz"
    mol.modified = False
    return mol


def _orientation_data_lines(lines: Sequence[str]) -> list[str]:
    """Return candidate Gaussian orientation table rows from a pasted block."""

    start: int | None = None
    header_keywords = ("Standard orientation:", "Input orientation:", "Z-Matrix orientation:")
    for i, line in enumerate(lines):
        if any(keyword in line for keyword in header_keywords):
            start = i + 1
            break
    if start is None:
        # The user may paste only the table body/header without the title.
        for i, line in enumerate(lines):
            stripped = line.strip().lower()
            if "center" in stripped and "atomic" in stripped and "coordinates" in stripped:
                start = i + 1
                break
    if start is None:
        return []

    # Skip dashed/header lines until rows shaped like Gaussian orientation data begin.
    rows: list[str] = []
    seen_data = False
    for line in lines[start:]:
        stripped = line.strip()
        if not stripped:
            if seen_data:
                break
            continue
        if set(stripped) <= {"-"}:
            if seen_data:
                break
            continue
        low = stripped.lower()
        if any(word in low for word in ("center", "number", "type", "coordinates", "angstrom")):
            continue
        parts = stripped.split()
        if len(parts) >= 6 and parts[0].lstrip("+-").isdigit() and parts[1].lstrip("+-").isdigit():
            rows.append(stripped)
            seen_data = True
        elif seen_data:
            break
    return rows


def _parse_gaussian_orientation_text(text: str) -> Molecule:
    lines = _nonempty_lines(text)
    rows = _orientation_data_lines(lines)
    if not rows:
        # Also accept a raw Gaussian orientation body: center atomic type x y z.
        rows = [line.strip() for line in lines if _looks_like_gaussian_orientation_row(line.split())]
    atoms: list[Atom] = []
    for row in rows:
        parts = row.split()
        if not _looks_like_gaussian_orientation_row(parts):
            continue
        try:
            atoms.append(Atom(normalized_symbol(parts[1]), _to_float(parts[-3]), _to_float(parts[-2]), _to_float(parts[-1])))
        except Exception:
            continue
    if not atoms:
        raise CoordinateTextParseError("Gaussian orientation表から座標を検出できませんでした。")
    return _make_molecule(atoms, name="Gaussian orientation", source_format="gaussian_orientation", comment="Gaussian orientation")


def _looks_like_gaussian_orientation_row(parts: Sequence[str]) -> bool:
    if len(parts) < 6:
        return False
    if not parts[0].lstrip("+-").isdigit() or not parts[1].lstrip("+-").isdigit():
        return False
    try:
        _to_float(parts[-3]); _to_float(parts[-2]); _to_float(parts[-1])
    except Exception:
        return False
    return True


def _parse_simple_coordinate_rows(text: str) -> Molecule:
    atoms: list[Atom] = []
    skipped_nonempty = 0
    for line in _nonempty_lines(text):
        stripped = line.strip()
        if stripped.startswith(("#", "!", "--")):
            continue
        parts = stripped.replace(",", " ").split()
        atom: Atom | None = None
        if len(parts) >= 4 and _is_symbol_or_atomic_number(parts[0]):
            try:
                atom = Atom(normalized_symbol(parts[0]), _to_float(parts[1]), _to_float(parts[2]), _to_float(parts[3]))
            except Exception:
                atom = None
        if atom is None and len(parts) >= 4 and _is_symbol_or_atomic_number(parts[-4]):
            # Accept table rows like: index symbol x y z, label symbol x y z, etc.
            try:
                atom = Atom(normalized_symbol(parts[-4]), _to_float(parts[-3]), _to_float(parts[-2]), _to_float(parts[-1]))
            except Exception:
                atom = None
        if atom is None:
            skipped_nonempty += 1
            continue
        atoms.append(atom)
    if not atoms:
        raise CoordinateTextParseError("一般座標行から座標を検出できませんでした。")
    # Avoid accepting arbitrary prose with one accidental numeric triplet.
    if len(atoms) == 1 and skipped_nonempty > 3:
        raise CoordinateTextParseError("座標行として解釈できる行が少なすぎます。")
    return _make_molecule(atoms, name="coordinate text", source_format="coordinate_rows", comment="coordinate rows")


def _is_symbol_or_atomic_number(value: str) -> bool:
    sym = normalized_symbol(value)
    return bool(sym and sym != "X") or value.strip().isdigit()


def _parse_with_temp_file(text: str, suffix: str, reader: Callable[[str], Molecule]) -> Molecule:
    with tempfile.NamedTemporaryFile("w", suffix=suffix, prefix="molevia_coordinate_text_", encoding="utf-8", delete=False) as fh:
        fh.write(text)
        path = fh.name
    try:
        mol = reader(path)
        mol.path = "__coordinate_text__"
        return mol
    finally:
        try:
            Path(path).unlink()
        except OSError:
            pass


def _parse_sdf_text(text: str) -> Molecule:
    mols = _parse_with_temp_file(text, ".sdf", lambda path: read_sdf_all(path)[0])
    return mols


def _candidate_parsers(preferred_format: str | None) -> list[tuple[str, str, Callable[[str], Molecule]]]:
    registry: dict[str, tuple[str, Callable[[str], Molecule]]] = {
        "xyz": ("XYZ", _parse_xyz_text),
        "gaussian_orientation": ("Gaussian orientation", _parse_gaussian_orientation_text),
        "gaussian": ("Gaussian input", lambda text: _parse_with_temp_file(text, ".gjf", read_gaussian_input)),
        "pdb": ("PDB", lambda text: _parse_with_temp_file(text, ".pdb", read_pdb)),
        "mol": ("MOL V2000", lambda text: _parse_with_temp_file(text, ".mol", read_mol)),
        "sdf": ("SDF", _parse_sdf_text),
        "mol2": ("MOL2", lambda text: _parse_with_temp_file(text, ".mol2", read_mol2)),
        "cif": ("CIF", lambda text: _parse_with_temp_file(text, ".cif", read_cif)),
        "coordinate_rows": ("一般座標行", _parse_simple_coordinate_rows),
    }
    preferred = normalize_coordinate_text_format(preferred_format) if preferred_format else "xyz"
    order = [
        "gaussian_orientation",
        preferred,
        "xyz",
        "gaussian",
        "pdb",
        "mol2",
        "mol",
        "sdf",
        "cif",
        "coordinate_rows",
    ]
    seen: set[str] = set()
    result: list[tuple[str, str, Callable[[str], Molecule]]] = []
    for key in order:
        if key in seen or key not in registry:
            continue
        seen.add(key)
        label, parser = registry[key]
        result.append((key, label, parser))
    return result


def parse_coordinate_text(text: str, preferred_format: str | None = None) -> ParsedCoordinateText:
    if not text or not text.strip():
        raise CoordinateTextParseError("座標テキストが空です。")
    errors: list[str] = []
    for key, label, parser in _candidate_parsers(preferred_format):
        try:
            mol = parser(text)
            if not getattr(mol, "atoms", None):
                raise CoordinateTextParseError("原子座標を検出できませんでした。")
            mol.metadata.setdefault("coordinate_text_parse_format", key)
            return ParsedCoordinateText(mol, key, label)
        except Exception as exc:
            errors.append(f"{label}: {exc}")
    detail = "\n".join(errors[:8])
    raise CoordinateTextParseError("座標テキストを解釈できませんでした。\n" + _supported_formats_message() + "\n" + detail)


def update_molecule_from_coordinate_text(mol: Molecule, text: str, preferred_format: str | None = None) -> ParsedCoordinateText:
    parsed = parse_coordinate_text(text, preferred_format)
    parsed_mol = parsed.molecule
    mol.atoms = [Atom(atom.symbol, atom.x, atom.y, atom.z, atom.charge) for atom in parsed_mol.atoms]
    mol.bonds = [Bond(bond.i, bond.j, bond.order) for bond in getattr(parsed_mol, "bonds", [])]
    if not mol.bonds:
        from molecule_editor.core.bonds import infer_bonds
        from molecule_editor.core.bond_order_inference import mark_inferred_bond_connectivity

        infer_bonds(mol)
        mark_inferred_bond_connectivity(mol, source="coordinate_text")
    from molecule_editor.core.bond_order_inference import apply_auto_bond_order_inference

    apply_auto_bond_order_inference(mol)
    mol.comment = parsed_mol.comment or mol.comment
    mol.metadata["last_coordinate_text_parse_format"] = parsed.format_key
    mol.metadata["last_coordinate_text_parse_label"] = parsed.label
    mol.modified = True
    return parsed
