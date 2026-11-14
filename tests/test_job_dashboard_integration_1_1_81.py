from __future__ import annotations

from pathlib import Path

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, Program
from molecule_editor.core.job_dashboard_integration import (
    LocalRunProfile,
    JobDashboardIntegrationModel,
    built_in_scheduler_profiles,
    discover_output_candidates,
    load_local_run_profiles,
    save_local_run_profiles,
)
from molecule_editor.core.remote_jobs import RemoteJobStatus
from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType
from molecule_editor.core.remote_transport import MockRemoteTransport, RemoteCommandResult


def _water_calc() -> CalculationInput:
    return CalculationInput(
        title="water opt",
        program=Program.GAUSSIAN,
        coordinates=(
            Coordinate("O", 0.0, 0.0, 0.0),
            Coordinate("H", 0.0, 0.0, 1.0),
            Coordinate("H", 1.0, 0.0, 0.0),
        ),
    )


def _profile(scheduler: SchedulerType) -> RemoteProfile:
    return RemoteProfile(
        name=f"test-{scheduler.value}",
        host="cluster.local",
        user="user",
        scheduler=scheduler,
        remote_workdir="/work/molevia",
        cores=4,
        memory_gb=8,
        walltime="02:00:00",
        program_commands={"gaussian": "g16 < {input} > {log}"},
    )


def test_1_1_81_submit_script_preview_for_slurm_pbs_and_shell() -> None:
    calc = _water_calc()

    slurm = JobDashboardIntegrationModel.submit_preview(calc, _profile(SchedulerType.SLURM))
    pbs = JobDashboardIntegrationModel.submit_preview(calc, _profile(SchedulerType.PBS))
    shell = JobDashboardIntegrationModel.submit_preview(calc, _profile(SchedulerType.SHELL))

    assert slurm.is_ready
    assert "#SBATCH" in slurm.submit_script_text
    assert "sbatch" in " ".join(slurm.submit_command)
    assert pbs.is_ready
    assert "#PBS" in pbs.submit_script_text
    assert "qsub" in " ".join(pbs.submit_command)
    assert shell.is_ready
    assert "bash" in " ".join(shell.submit_command)
    assert "touch" in shell.submit_script_text


def test_1_1_81_local_run_profile_roundtrip(tmp_path: Path) -> None:
    profile = LocalRunProfile(
        name="local xtb",
        program_id="xtb",
        executable="xtb",
        work_dir=str(tmp_path),
        command_template="{executable} {input} --opt > {log}",
        auto_load_results=True,
    )
    path = save_local_run_profiles([profile], tmp_path / "local_profiles.json")
    loaded = load_local_run_profiles(path)

    assert loaded == [profile]
    assert "xtb" in profile.preview_command(input_path="water.xyz", log_path="xtb.log")


def test_1_1_81_fake_job_state_transitions_and_dashboard_rows(tmp_path: Path) -> None:
    model = JobDashboardIntegrationModel.from_store(tmp_path / "jobs.jsonl")
    profile = _profile(SchedulerType.SLURM)
    transport = MockRemoteTransport()
    transport.command_outputs["squeue -h -j 12345 -o %T"] = RemoteCommandResult(("squeue",), 0, "RUNNING\n", "")
    transport.command_outputs["squeue -h -j 12345 -o %T"] = RemoteCommandResult(("squeue",), 0, "RUNNING\n", "")

    package, state = model.submit_fake_job(_water_calc(), profile, transport)
    assert package.submit_script_text
    assert state.status == RemoteJobStatus.SUBMITTED
    assert state.remote_job_id == "12345"

    running = model.transition_fake_job(state.job_uuid, RemoteJobStatus.RUNNING, "scheduler says running")
    assert running is not None and running.status == RemoteJobStatus.RUNNING
    finished = model.transition_fake_job(state.job_uuid, RemoteJobStatus.FINISHED, "normal termination")
    assert finished is not None and finished.status == RemoteJobStatus.FINISHED
    failed = model.transition_fake_job(state.job_uuid, RemoteJobStatus.FAILED, "link error")
    assert failed is not None and failed.status == RemoteJobStatus.FAILED
    rows = model.rows(include_archived=True)
    assert rows[0].job_name == "water_opt"
    assert rows[0].status in {"失敗", "終了"}


def test_1_1_81_output_candidate_detection_prefers_program_results(tmp_path: Path) -> None:
    log = tmp_path / "water.log"
    fchk = tmp_path / "water.fchk"
    chk = tmp_path / "water.chk"
    err = tmp_path / "water.err"
    for path in (log, fchk, chk, err):
        path.write_text("data", encoding="utf-8")

    plan = discover_output_candidates(tmp_path, program_id="gaussian")

    assert str(log) in plan.loadable_files
    assert str(fchk) in plan.loadable_files
    assert str(chk) in plan.sidecar_files
    assert plan.preferred_file == str(log)
    assert plan.has_loadable_files


def test_1_1_81_built_in_scheduler_profiles_cover_required_schedulers() -> None:
    profiles = built_in_scheduler_profiles()
    schedulers = {profile.scheduler for profile in profiles}

    assert {SchedulerType.SLURM, SchedulerType.PBS, SchedulerType.SHELL}.issubset(schedulers)
    assert all(profile.command_for("gaussian") for profile in profiles)
