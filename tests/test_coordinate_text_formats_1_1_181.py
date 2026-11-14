from __future__ import annotations

from molecule_editor.core.coordinate_text import (
    COORDINATE_TEXT_FORMATS,
    molecule_to_coordinate_text,
    normalize_coordinate_text_format,
)
from molecule_editor.core.models import Atom, Bond, Molecule


def _water() -> Molecule:
    return Molecule(
        "water",
        "",
        [Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.95, 0.0, 0.0), Atom("H", -0.25, 0.90, 0.0)],
        [Bond(0, 1, 1), Bond(0, 2, 1)],
    )


def test_coordinate_text_formats_are_registered() -> None:
    keys = [fmt.key for fmt in COORDINATE_TEXT_FORMATS]
    assert keys == ["xyz", "gaussian", "pdb", "mol", "sdf", "mol2", "cif"]
    assert normalize_coordinate_text_format("gjf") == "gaussian"
    assert normalize_coordinate_text_format("unknown") == "xyz"


def test_molecule_to_coordinate_text_exports_multiple_formats() -> None:
    mol = _water()
    assert molecule_to_coordinate_text(mol, "xyz").splitlines()[0] == "3"
    assert "#p hf/3-21g" in molecule_to_coordinate_text(mol, "gaussian")
    assert molecule_to_coordinate_text(mol, "pdb").startswith("HETATM")
    assert "V2000" in molecule_to_coordinate_text(mol, "mol")
    assert "$$$$" in molecule_to_coordinate_text(mol, "sdf")
    assert "@<TRIPOS>MOLECULE" in molecule_to_coordinate_text(mol, "mol2")
    assert "_atom_site_Cartn_x" in molecule_to_coordinate_text(mol, "cif")
