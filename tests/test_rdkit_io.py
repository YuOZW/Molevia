from pathlib import Path

from molecule_editor.core import rdkit_io
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.molecule_io import read_mol, read_mol2, read_pdb, read_sdf_all, write_mol


def test_mol_v3000_is_read_with_rdkit_fallback(tmp_path: Path) -> None:
    path = tmp_path / "co2_v3000.mol"
    mol = Molecule(
        "co2",
        str(path),
        [Atom("O", -1.2, 0.0, 0.0), Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.2, 0.0, 0.0)],
        [Bond(0, 1, 2), Bond(1, 2, 2)],
    )
    rdkit_io.write_mol(mol, path, force_v3000=True)

    loaded = read_mol(str(path))

    assert loaded.metadata["rdkit_reader"] is True
    assert len(loaded.atoms) == 3
    assert [b.order for b in loaded.bonds] == [2, 2]


def test_sdf_properties_are_preserved_in_metadata(tmp_path: Path) -> None:
    path = tmp_path / "prop.sdf"
    mol = Molecule(
        "tagged",
        str(path),
        [Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.2, 0.0, 0.0)],
        [Bond(0, 1, 2)],
        metadata={"sdf_properties": {"SOURCE_ID": "abc-123", "NOTE": "kept"}},
    )
    write_mol(mol, str(path), sdf=True)

    loaded = read_sdf_all(str(path))[0]

    assert loaded.metadata["sdf_properties"]["SOURCE_ID"] == "abc-123"
    assert loaded.metadata["sdf_properties"]["NOTE"] == "kept"


def test_pdb_residue_and_chain_metadata_are_preserved(tmp_path: Path) -> None:
    path = tmp_path / "gly.pdb"
    path.write_text(
        "ATOM      1  N   GLY A  42      11.104  13.207   9.321  1.00 20.00           N  \n"
        "ATOM      2  CA  GLY A  42      12.000  13.500   9.000  1.00 20.00           C  \n"
        "CONECT    1    2\nEND\n",
        encoding="utf-8",
    )

    mol = read_pdb(str(path))

    atom_props = mol.metadata["atom_properties"]
    assert atom_props[0]["residue_name"] == "GLY"
    assert atom_props[0]["chain_id"] == "A"
    assert atom_props[0]["residue_number"] == 42
    assert atom_props[1]["atom_name"] == "CA"


def test_mol2_atom_types_are_preserved(tmp_path: Path) -> None:
    path = tmp_path / "mini.mol2"
    path.write_text(
        "@<TRIPOS>MOLECULE\nethene\n 2 1 0 0 0\nSMALL\nUSER_CHARGES\n"
        "@<TRIPOS>ATOM\n"
        "      1 C1          0.0000    0.0000    0.0000 C.2       1 MOL        0.0000\n"
        "      2 O1          1.2000    0.0000    0.0000 O.2       1 MOL        0.0000\n"
        "@<TRIPOS>BOND\n     1    1    2 2\n",
        encoding="utf-8",
    )

    mol = read_mol2(str(path))

    assert [p["mol2_atom_type"] for p in mol.metadata["atom_properties"]] == ["C.2", "O.2"]
    assert mol.bonds[0].order == 2
