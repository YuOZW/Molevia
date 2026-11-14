from molecule_editor.core.calculation_input import CalculationInput, Coordinate, Program
from molecule_editor.core.lammps_data_writer import lammps_data_text


def test_lammps_data_writer_emits_atoms_and_masses() -> None:
    calc = CalculationInput(
        program=Program.LAMMPS,
        title="methane",
        coordinates=(Coordinate("C", 0, 0, 0), Coordinate("H", 1, 0, 0)),
    )
    text = lammps_data_text(calc)
    assert "2 atoms" in text
    assert "Masses" in text
    assert "Atoms # full" in text
    assert "# C" in text
    assert "# H" in text
