from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.document_io import read_structure_documents
from molecule_editor.core.documents import (
    DOCUMENT_READ_ONLY_REASON_KEY,
    DocumentKind,
    capabilities_for_molecule,
    document_kind_for_molecule,
)
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.molecule_io import read_structure_file, write_mol

ROOT = Path(__file__).resolve().parents[1]


def _write_xyz(path: Path, frames: int = 1) -> None:
    frame_texts = []
    for i in range(frames):
        frame_texts.append(f"2\nframe {i + 1}\nH 0 0 0\nH 0 0 {0.74 + i * 0.01:.2f}\n")
    path.write_text("\n".join(frame_texts), encoding="utf-8")


def _write_sdf(path: Path, molecules: int = 1) -> None:
    parts = []
    for i in range(molecules):
        tmp = path.with_name(f"tmp_{i}.mol")
        write_mol(
            Molecule(
                f"mol-{i + 1}",
                str(tmp),
                [Atom("C", 0, 0, 0), Atom("H", 0, 0, 1.0 + i * 0.1)],
                [Bond(0, 1, 1)],
            ),
            str(tmp),
            sdf=True,
        )
        parts.append(tmp.read_text(encoding="utf-8"))
        tmp.unlink()
    path.write_text("".join(parts), encoding="utf-8")


def _write_gaussian_input(path: Path) -> None:
    path.write_text(
        "%chk=water.chk\n#p hf/sto-3g opt\n\nwater\n\n0 1\nO 0 0 0\nH 0 0 0.96\nH 0.92 0 0\n\n",
        encoding="utf-8",
    )


def _write_pdb(path: Path) -> None:
    path.write_text(
        "HETATM    1  O   HOH A   1       0.000   0.000   0.000  1.00  0.00           O\n"
        "HETATM    2  H1  HOH A   1       0.000   0.000   0.960  1.00  0.00           H\n"
        "CONECT    1    2\nEND\n",
        encoding="utf-8",
    )


def _write_cif(path: Path) -> None:
    path.write_text(
        """data_water
_cell_length_a 10.0
_cell_length_b 10.0
_cell_length_c 10.0
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P 1'
_space_group_IT_number 1
loop_
_space_group_symop_operation_xyz
'x,y,z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
O1 O 0.000 0.000 0.000
H1 H 0.096 0.000 0.000
""",
        encoding="utf-8",
    )


@pytest.mark.parametrize("suffix", [".xyz"])
def test_single_structure_xyz_is_editable_when_loaded(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / f"single{suffix}"
    _write_xyz(path, frames=1)

    mols = read_structure_file(str(path))

    assert len(mols) == 1
    assert document_kind_for_molecule(mols[0]) is DocumentKind.MOLECULE
    assert mols[0].read_only is False
    assert capabilities_for_molecule(mols[0]).geometry_editable is True


def test_multiframe_xyz_is_locked_when_loaded_from_file_api(tmp_path: Path) -> None:
    path = tmp_path / "trajectory.xyz"
    _write_xyz(path, frames=2)

    mols = read_structure_file(str(path))

    assert len(mols) == 2
    assert {document_kind_for_molecule(mol) for mol in mols} == {DocumentKind.MOLECULE}
    assert all(mol.read_only for mol in mols)
    assert all(capabilities_for_molecule(mol).geometry_editable is False for mol in mols)
    assert {mol.metadata.get(DOCUMENT_READ_ONLY_REASON_KEY) for mol in mols} == {"multi_structure"}


def test_multiframe_xyz_is_locked_through_document_dispatcher(tmp_path: Path) -> None:
    path = tmp_path / "trajectory.xyz"
    _write_xyz(path, frames=2)

    docs = read_structure_documents(path)

    assert len(docs) == 2
    assert {doc.kind for doc in docs} == {DocumentKind.MOLECULE}
    assert all(doc.capabilities.geometry_editable is False for doc in docs)
    assert all(doc.molecule.read_only for doc in docs)
    assert {doc.molecule.metadata.get(DOCUMENT_READ_ONLY_REASON_KEY) for doc in docs} == {"multi_structure"}


def test_single_sdf_is_editable_but_multi_sdf_is_locked(tmp_path: Path) -> None:
    single = tmp_path / "single.sdf"
    multi = tmp_path / "multi.sdf"
    _write_sdf(single, molecules=1)
    _write_sdf(multi, molecules=2)

    single_mols = read_structure_file(str(single))
    multi_mols = read_structure_file(str(multi))

    assert len(single_mols) == 1
    assert single_mols[0].read_only is False
    assert capabilities_for_molecule(single_mols[0]).geometry_editable is True

    assert len(multi_mols) == 2
    assert all(document_kind_for_molecule(mol) is DocumentKind.MOLECULE for mol in multi_mols)
    assert all(mol.read_only for mol in multi_mols)
    assert all(capabilities_for_molecule(mol).geometry_editable is False for mol in multi_mols)
    assert {mol.metadata.get(DOCUMENT_READ_ONLY_REASON_KEY) for mol in multi_mols} == {"multi_structure"}


@pytest.mark.parametrize("suffix", [".gjf", ".com"])
def test_calculation_input_files_are_editable(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / f"input{suffix}"
    _write_gaussian_input(path)

    mols = read_structure_file(str(path))

    assert len(mols) == 1
    assert mols[0].source_format == "gaussian_input"
    assert document_kind_for_molecule(mols[0]) is DocumentKind.MOLECULE
    assert mols[0].read_only is False
    assert capabilities_for_molecule(mols[0]).geometry_editable is True


@pytest.mark.parametrize("suffix", [".mol", ".pdb"])
def test_single_structure_mol_and_pdb_files_are_editable(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / f"single{suffix}"
    if suffix == ".mol":
        write_mol(Molecule("single", str(path), [Atom("C", 0, 0, 0), Atom("H", 0, 0, 1)], [Bond(0, 1, 1)]), str(path))
    else:
        _write_pdb(path)

    mols = read_structure_file(str(path))

    assert len(mols) == 1
    assert document_kind_for_molecule(mols[0]) is DocumentKind.MOLECULE
    assert mols[0].read_only is False
    assert capabilities_for_molecule(mols[0]).geometry_editable is True


@pytest.mark.parametrize("suffix", [".log", ".out"])
def test_calculation_log_and_output_files_remain_locked(tmp_path: Path, suffix: str) -> None:
    source = ROOT / "tests" / "fixtures" / "gaussian" / "monomer_TD.log"
    path = tmp_path / f"calc{suffix}"
    path.write_text(source.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")

    mols = read_structure_file(str(path))

    assert len(mols) >= 1
    assert all(document_kind_for_molecule(mol) is DocumentKind.CALCULATION for mol in mols)
    assert all(mol.read_only for mol in mols)
    assert all(capabilities_for_molecule(mol).geometry_editable is False for mol in mols)


def test_cif_files_remain_locked(tmp_path: Path) -> None:
    path = tmp_path / "crystal.cif"
    _write_cif(path)

    mols = read_structure_file(str(path))

    assert len(mols) == 1
    assert document_kind_for_molecule(mols[0]) is DocumentKind.CRYSTAL
    assert mols[0].read_only is True
    assert capabilities_for_molecule(mols[0]).geometry_editable is False
