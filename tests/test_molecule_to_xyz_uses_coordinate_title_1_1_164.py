from __future__ import annotations

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.molecule_io import molecule_to_xyz_text


def test_molecule_to_xyz_prefers_coordinate_title_over_comment() -> None:
    mol = Molecule(
        name="fallback name",
        path="calc.log",
        atoms=[Atom("H", 0.0, 0.0, 0.0)],
        comment="Long Gaussian title that should not be used here",
        metadata={"coordinate_title": "Opt.1: E=-4899.3953552600"},
    )

    lines = molecule_to_xyz_text(mol).splitlines()

    assert lines[0] == "1"
    assert lines[1] == "Opt.1: E=-4899.3953552600"


def test_molecule_to_xyz_uses_display_title_before_comment_when_coordinate_title_absent() -> None:
    mol = Molecule(
        name="fallback name",
        path="calc.log",
        atoms=[Atom("H", 0.0, 0.0, 0.0)],
        comment="comment fallback",
        metadata={"display_title": "Freq: E=-75.0000000000"},
    )

    assert molecule_to_xyz_text(mol).splitlines()[1] == "Freq: E=-75.0000000000"


def test_molecule_to_xyz_preserves_legacy_comment_for_plain_xyz_molecule() -> None:
    mol = Molecule(
        name="water.xyz",
        path="water.xyz",
        atoms=[Atom("O", 0.0, 0.0, 0.0)],
        comment="original xyz comment",
        metadata={},
    )

    assert molecule_to_xyz_text(mol).splitlines()[1] == "original xyz comment"


def test_molecule_to_xyz_comment_line_is_single_line() -> None:
    mol = Molecule(
        name="fallback name",
        path="calc.log",
        atoms=[Atom("H", 0.0, 0.0, 0.0)],
        metadata={"coordinate_title": "Opt.1\nE=-1.0"},
    )

    assert molecule_to_xyz_text(mol).splitlines()[1] == "Opt.1 E=-1.0"
