from pathlib import Path

from molecule_editor.core.documents import DocumentKind, capabilities_for_molecule, document_kind_for_molecule
from molecule_editor.core.molecule_io import read_structure_file

ROOT = Path(__file__).resolve().parents[1]
BOHR_PER_ANGSTROM = 1.8897259886


def _minimal_fchk_text() -> str:
    coords_bohr = [0.0, 0.0, 0.0, 0.9572 * BOHR_PER_ANGSTROM, 0.0, 0.0, -0.2399872 * BOHR_PER_ANGSTROM, 0.927297 * BOHR_PER_ANGSTROM, 0.0]
    coord_lines = " ".join(f"{v:.10E}" for v in coords_bohr)
    return f"""Water test fchk
# HF/STO-3G
Number of atoms                            I                3
Charge                                     I                0
Multiplicity                               I                1
Number of alpha electrons                  I                5
Number of beta electrons                   I                5
Number of basis functions                  I                7
Number of independent functions            I                7
Total Energy                               R       -7.600000000000E+01
Atomic numbers                             I   N=           3
 8 1 1
Current cartesian coordinates              R   N=           9
 {coord_lines}
Alpha Orbital Energies                     R   N=           7
 -20.0 -1.0 -0.5 -0.3 -0.1 0.2 0.4
Mulliken Charges                           R   N=           3
 -0.8 0.4 0.4
Dipole Moment                              R   N=           3
 0.0 0.0 0.1
"""


def test_minimal_fchk_is_calculation_document(tmp_path: Path) -> None:
    path = tmp_path / "water.fchk"
    path.write_text(_minimal_fchk_text(), encoding="utf-8")

    mols = read_structure_file(str(path))
    mol = mols[0]

    assert len(mols) == 1
    assert len(mol.atoms) == 3
    assert [a.symbol for a in mol.atoms] == ["O", "H", "H"]
    assert mol.source_format == "gaussian_fchk"
    assert mol.read_only is True
    assert document_kind_for_molecule(mol) is DocumentKind.CALCULATION
    assert capabilities_for_molecule(mol).geometry_editable is False
    assert mol.metadata["fchk"]["n_basis"] == 7
    assert len(mol.metadata["orbital_analysis"]["orbitals"]) == 7


def test_gaussian_log_reader_marks_calculation_results_read_only() -> None:
    mols = read_structure_file(str(ROOT / "tests" / "fixtures" / "gaussian" / "monomer_TD.log"))

    assert len(mols) == 2
    final = mols[-1]
    assert final.source_format == "gaussian_log"
    assert final.read_only is True
    assert document_kind_for_molecule(final) is DocumentKind.CALCULATION
    assert capabilities_for_molecule(final).geometry_editable is False
    assert len(final.atoms) == 19
    assert final.metadata["job_type"] == "TD-DFT"
    assert final.metadata["latest_energy_hartree"] is not None
    assert len(final.metadata["orbital_analysis"]["orbitals"]) >= 1


def test_minimal_cif_is_crystal_document(tmp_path: Path) -> None:
    path = tmp_path / "water.cif"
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
H2 H -0.024 0.093 0.000
""",
        encoding="utf-8",
    )

    mols = read_structure_file(str(path))
    mol = mols[0]

    assert len(mols) == 1
    assert mol.source_format == "cif"
    assert mol.read_only is True
    assert document_kind_for_molecule(mol) is DocumentKind.CRYSTAL
    assert capabilities_for_molecule(mol).geometry_editable is False
    assert mol.metadata["crystal_display_mode"] == "asymmetric"
    assert mol.metadata["crystal_summary"]["asymmetric_unit_atoms"] == 3
    assert mol.metadata["cif_data_block_name"] == "water"
