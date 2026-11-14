from pathlib import Path

from molecule_editor.core.document_io import read_structure_documents
from molecule_editor.core.document_options import DocumentLoadOptions, coerce_load_options, default_load_options
from molecule_editor.core.molecule_io import read_pdb


def test_document_load_options_defaults_preserve_existing_behavior() -> None:
    opts = default_load_options()

    assert opts.read_intermediate_geometries is True
    assert opts.infer_weak_bonds is True
    assert opts.preserve_sdf_properties is True
    assert coerce_load_options(None) == opts


def test_document_load_options_can_disable_pdb_residue_metadata(tmp_path: Path) -> None:
    path = tmp_path / "gly.pdb"
    path.write_text(
        "ATOM      1  N   GLY A  42      11.104  13.207   9.321  1.00 20.00           N  \nEND\n",
        encoding="utf-8",
    )
    opts = DocumentLoadOptions(preserve_pdb_residue_info=False)

    mol = read_pdb(str(path), opts)

    assert "residue_name" not in mol.metadata["atom_properties"][0]


def test_document_io_accepts_load_options(tmp_path: Path) -> None:
    path = tmp_path / "one.xyz"
    path.write_text("1\nhelium\nHe 0 0 0\n", encoding="utf-8")

    docs = read_structure_documents(path, DocumentLoadOptions(infer_weak_bonds=False))

    assert len(docs) == 1
    assert docs[0].molecule.name == "one.xyz"
