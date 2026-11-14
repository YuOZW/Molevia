from pathlib import Path

from molecule_editor.core.document_io import read_structure_documents
from molecule_editor.core.documents import DocumentKind
from molecule_editor.core.molden import read_molden


def test_molden_reader_atoms_frequencies_and_orbitals(tmp_path: Path):
    path = tmp_path / "water.molden"
    path.write_text(
        """[Molden Format]\n[Atoms] Angs\nO 1 8 0.000000 0.000000 0.000000\nH 2 1 0.000000 0.000000 0.960000\nH 3 1 0.920000 0.000000 -0.240000\n[FREQ]\n3657.0 1595.0\n[INT]\n10.0 20.0\n[MO]\n Sym= A1\n Ene= -0.500000\n Spin= Alpha\n Occup= 2.000000\n 1 0.1\n Sym= B2\n Ene= 0.100000\n Spin= Alpha\n Occup= 0.000000\n 1 0.2\n""",
        encoding="utf-8",
    )
    mol = read_molden(str(path))
    assert mol.source_format == "molden"
    assert len(mol.atoms) == 3
    assert mol.metadata["calculation_result"]["program"] == "Molden"
    assert len(mol.metadata["frequencies"]) == 2
    assert mol.metadata["orbital_analysis"]["orbitals"][0]["occupation"] == 2.0


def test_molden_document_io_returns_calculation_document(tmp_path: Path):
    path = tmp_path / "h2.mold"
    path.write_text("[Molden Format]\n[Atoms] Angs\nH 1 1 0 0 0\nH 2 1 0 0 0.74\n", encoding="utf-8")
    docs = read_structure_documents(path)
    assert len(docs) == 1
    assert docs[0].kind == DocumentKind.CALCULATION
