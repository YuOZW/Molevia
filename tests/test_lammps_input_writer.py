from pathlib import Path

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, JobStep, Program
from molecule_editor.core.lammps_input_writer import lammps_input_package, lammps_input_text, write_lammps_input
from molecule_editor.core.lammps_options import LammpsOptions


def test_lammps_input_writer_creates_script_and_data_package(tmp_path: Path) -> None:
    calc = CalculationInput(
        program=Program.LAMMPS,
        title="two_atoms",
        coordinates=(Coordinate("C", 0, 0, 0), Coordinate("C", 1.5, 0, 0)),
        steps=(JobStep(lammps_options=LammpsOptions(run_steps=250, pair_coeff_lines=("pair_coeff * * 0.1 3.5",))),),
    )
    text = lammps_input_text(calc)
    assert "read_data molecule.data" in text
    assert "run 250" in text
    assert "pair_coeff * *" in text
    package = lammps_input_package(calc)
    assert set(package) == {"in.lammps", "molecule.data"}
    paths = write_lammps_input(calc, tmp_path / "in.lammps")
    assert {p.name for p in paths} == {"in.lammps", "molecule.data"}
