from pathlib import Path

import pytest

from molecule_editor.core.documents import DocumentKind, capabilities_for_molecule, document_kind_for_molecule
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.molecule_io import (
    formula,
    read_mol,
    read_sdf_all,
    read_structure_file,
    read_xyz,
    read_xyz_all,
    update_molecule_from_xyz_text,
    write_mol,
)

ROOT = Path(__file__).resolve().parents[1]


def test_xyz_reader_infers_water_bonds() -> None:
    mol = read_xyz(str(ROOT / "tests" / "fixtures" / "structures" / "water.xyz"))

    assert mol.source_format == "xyz"
    assert len(mol.atoms) == 3
    assert formula(mol) == "H2O"
    assert len(mol.bonds) == 2
    assert document_kind_for_molecule(mol) is DocumentKind.MOLECULE
    assert capabilities_for_molecule(mol).geometry_editable is True


def test_multiframe_xyz_reader(tmp_path: Path) -> None:
    xyz = tmp_path / "two.xyz"
    xyz.write_text(
        "2\nfirst\nH 0 0 0\nH 0 0 0.74\n\n2\nsecond\nH 0 0 0\nCl 0 0 1.2\n",
        encoding="utf-8",
    )

    frames = read_xyz_all(str(xyz))

    assert len(frames) == 2
    assert frames[0].metadata["frame_index"] == 1
    assert frames[1].metadata["frame_index"] == 2
    assert [a.symbol for a in frames[1].atoms] == ["H", "Cl"]


def test_update_molecule_from_xyz_text_replaces_geometry_and_marks_modified() -> None:
    mol = Molecule("tmp", "", [Atom("He", 0.0, 0.0, 0.0)])

    update_molecule_from_xyz_text(mol, "3\nwater\nO 0 0 0\nH 0.96 0 0\nH -0.24 0.93 0\n")

    assert len(mol.atoms) == 3
    assert formula(mol) == "H2O"
    assert len(mol.bonds) == 2
    assert mol.modified is True


def test_mol_writer_reader_preserves_bond_orders(tmp_path: Path) -> None:
    path = tmp_path / "ethene.mol"
    mol = Molecule(
        "ethene",
        str(path),
        [Atom("C", -0.67, 0.0, 0.0), Atom("C", 0.67, 0.0, 0.0)],
        bonds=[Bond(0, 1, 2)],
    )
    write_mol(mol, str(path))

    loaded = read_mol(str(path))

    assert len(loaded.atoms) == 2
    assert [(b.i, b.j, b.order) for b in loaded.bonds] == [(0, 1, 2)]
    assert loaded.source_format == "mol"


def test_sdf_writer_reader_preserves_aromatic_bond_orders(tmp_path: Path) -> None:
    path = tmp_path / "benzene.sdf"
    mol = Molecule(
        "benzene",
        str(path),
        [Atom("C", float(i), 0.0, 0.0) for i in range(6)],
        bonds=[Bond(i, (i + 1) % 6, 4) for i in range(6)],
    )

    write_mol(mol, str(path), sdf=True)
    loaded = read_sdf_all(str(path))[0]

    assert [bond.order for bond in loaded.bonds] == [4] * 6


def test_sdf_reader_reads_multiple_mol_blocks(tmp_path: Path) -> None:
    path1 = tmp_path / "a.sdf"
    path2 = tmp_path / "b.sdf"
    write_mol(Molecule("hydrogen", str(path1), [Atom("H", 0, 0, 0), Atom("H", 0, 0, 0.74)], [Bond(0, 1, 1)]), str(path1), sdf=True)
    write_mol(Molecule("oxygen", str(path2), [Atom("O", 0, 0, 0), Atom("O", 0, 0, 1.21)], [Bond(0, 1, 2)]), str(path2), sdf=True)
    combined = tmp_path / "multi.sdf"
    combined.write_text(path1.read_text(encoding="utf-8") + path2.read_text(encoding="utf-8"), encoding="utf-8")

    mols = read_sdf_all(str(combined))

    assert len(mols) == 2
    assert [m.name for m in mols] == ["hydrogen", "oxygen"]
    assert [len(m.bonds) for m in mols] == [1, 1]
    assert mols[1].bonds[0].order == 2


def test_unsupported_extension_raises(tmp_path: Path) -> None:
    path = tmp_path / "bad.foo"
    path.write_text("", encoding="utf-8")

    with pytest.raises(ValueError, match="未対応の拡張子"):
        read_structure_file(str(path))
