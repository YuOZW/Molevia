from pathlib import Path

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, JobStep, Program
from molecule_editor.core.lammps_options import LammpsOptions
from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType
from molecule_editor.core.remote_transport import MockRemoteTransport
from molecule_editor.core.remote_workflows import build_remote_job_package, run_mockable_remote_workflow


def test_psi4_remote_package_uses_stage15_writer(tmp_path: Path) -> None:
    profile = RemoteProfile(name="mock", host="cluster", scheduler=SchedulerType.SHELL, program_commands={"psi4": "psi4 {input} {log}"})
    calc = CalculationInput(program=Program.PSI4, title="h2o", coordinates=(Coordinate("O", 0, 0, 0),))
    package, state = run_mockable_remote_workflow(calc, profile, MockRemoteTransport(), local_stage_dir=tmp_path)
    assert package.input_filename == "h2o.dat"
    assert "set_num_threads" in package.input_text
    assert state.status.value == "submitted"


def test_lammps_remote_package_includes_data_file() -> None:
    profile = RemoteProfile(name="mock", host="cluster", scheduler=SchedulerType.SLURM, program_commands={"lammps": "lmp -in {input} > {log}"})
    calc = CalculationInput(
        program=Program.LAMMPS,
        title="md_box",
        coordinates=(Coordinate("C", 0, 0, 0), Coordinate("H", 1, 0, 0)),
        steps=(JobStep(lammps_options=LammpsOptions(pair_coeff_lines=("pair_coeff * * 0.1 3.5",))),),
    )
    package = build_remote_job_package(calc, profile)
    assert package.input_filename == "in.lammps"
    assert "molecule.data" in package.extra_files
    assert "cd" in package.submit_script_text
