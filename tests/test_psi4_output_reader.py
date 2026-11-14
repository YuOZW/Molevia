from pathlib import Path

from molecule_editor.core.psi4_output import is_psi4_output, read_psi4_output, read_psi4_output_all


def test_psi4_output_reader_extracts_common_sections(tmp_path: Path):
    out = tmp_path / "psi4.out"
    out.write_text("""
Psi4: An Open-Source Ab Initio Electronic Structure Package
Geometry (in Angstrom)
O  0.000000 0.000000 0.000000
H  0.000000 0.000000 0.960000
H  0.920000 0.000000 -0.240000

Total Energy = -76.026760737
Frequencies:  1595.0 3657.0 3756.0
Mulliken charges
1 O -0.8
2 H 0.4
3 H 0.4

Dipole Moment: X 0.000 Y 0.100 Z 0.200
""", encoding="utf-8")
    assert is_psi4_output(out)
    result = read_psi4_output(out)
    assert result.program_id == "psi4"
    assert len(result.structures[0].atoms) == 3
    assert result.energies[-1].energy_hartree == -76.026760737
    assert len(result.frequencies) == 3
    assert len(result.charges) == 3
    mol = read_psi4_output_all(out)[0]
    assert mol.metadata["program_id"] == "psi4"
    assert mol.metadata["frequency_summary"]
