from pathlib import Path

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, Program
from molecule_editor.core.remote_profiles import RemoteProfile
from molecule_editor.core.remote_transport import MockRemoteTransport, RemoteCommandResult
from molecule_editor.core.remote_workflows import (
    build_remote_job_package,
    cancel_remote_job,
    download_remote_results,
    refresh_remote_job_status,
    run_mockable_remote_workflow,
    tail_remote_log,
)
from molecule_editor.core.remote_jobs import RemoteJobStatus


def water_calc() -> CalculationInput:
    return CalculationInput(
        program=Program.GAUSSIAN,
        title="water opt",
        charge=0,
        multiplicity=1,
        coordinates=(
            Coordinate("O", 0.0, 0.0, 0.0),
            Coordinate("H", 0.0, 0.0, 0.96),
            Coordinate("H", 0.92, 0.0, -0.24),
        ),
    )


def test_build_gaussian_remote_job_package_contains_input_and_script() -> None:
    profile = RemoteProfile(host="cluster", scheduler="slurm", remote_workdir="/scratch/molevia", program_commands={"gaussian": "g16 < {input} > {log}"})
    package = build_remote_job_package(water_calc(), profile)
    assert package.program_id == "gaussian"
    assert package.input_filename == "water_opt.gjf"
    assert "#" in package.input_text
    assert "%chk" in package.input_text
    assert "#SBATCH" in package.submit_script_text
    assert "/scratch/molevia/water_opt" in package.remote_paths.remote_job_dir
    assert package.remote_paths.primary_log_file.endswith("water_opt.log")


def test_gaussian_remote_workflow_stages_and_submits_with_mock(tmp_path: Path) -> None:
    profile = RemoteProfile(host="cluster", scheduler="slurm", remote_workdir="/scratch/molevia", program_commands={"gaussian": "g16 < {input} > {log}"})
    transport = MockRemoteTransport()
    package, state = run_mockable_remote_workflow(water_calc(), profile, transport, local_stage_dir=tmp_path / "stage")
    assert state.status == RemoteJobStatus.SUBMITTED
    assert state.remote_job_id == "12345"
    assert package.remote_paths.input_file in transport.files
    assert package.remote_paths.submit_script in transport.files
    assert (tmp_path / "stage" / "submit.sh").exists()


def test_gaussian_remote_status_tail_cancel_download(tmp_path: Path) -> None:
    profile = RemoteProfile(host="cluster", scheduler="slurm", remote_workdir="/scratch/molevia", program_commands={"gaussian": "g16 < {input} > {log}"})
    package, state = run_mockable_remote_workflow(water_calc(), profile, MockRemoteTransport(), local_stage_dir=tmp_path / "stage")

    transport = MockRemoteTransport(
        files={package.remote_paths.primary_log_file: "SCF Done\n"},
        command_outputs={
            "squeue -h -j 12345 -o %T": RemoteCommandResult(("squeue",), 0, "RUNNING\n", ""),
            f"tail -n 80 {package.remote_paths.primary_log_file}": RemoteCommandResult(("tail",), 0, "SCF Done\n", ""),
            "scancel 12345": RemoteCommandResult(("scancel",), 0, "", ""),
        },
    )
    refresh_remote_job_status(profile, transport, state)
    assert state.status == RemoteJobStatus.RUNNING
    assert tail_remote_log(profile, transport, package).strip() == "SCF Done"
    cancel_remote_job(profile, transport, state)
    assert state.status == RemoteJobStatus.CANCELLED
    files = download_remote_results(profile, transport, state, local_dir=tmp_path / "download")
    assert files and files[0].read_text(encoding="utf-8") == "SCF Done\n"
