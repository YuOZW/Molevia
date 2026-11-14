from pathlib import Path

from molecule_editor.core.remote_jobs import RemoteJobState, RemoteJobStatus
from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType
from molecule_editor.core.remote_transport import MockRemoteTransport, RemoteCommandResult
from molecule_editor.gui.job_dashboard_model import JobDashboardModel, row_from_state, status_label


def _state() -> RemoteJobState:
    state = RemoteJobState(
        job_name="water_opt",
        program_id="gaussian",
        profile_name="test",
        scheduler="slurm",
        remote_job_dir="/remote/water_opt",
    )
    state.mark_submitted("12345")
    return state


def _profile() -> RemoteProfile:
    return RemoteProfile(name="test", host="cluster.local", scheduler=SchedulerType.SLURM, program_commands={"gaussian": "g16 < {input} > {log}"})


def test_job_dashboard_rows_and_status_labels() -> None:
    state = _state()
    row = row_from_state(state)

    assert row.status == "投入済み"
    assert row.job_name == "water_opt"
    assert row.remote_job_id == "12345"
    assert status_label(RemoteJobStatus.RUNNING) == "実行中"


def test_job_dashboard_model_persists_and_duplicates(tmp_path: Path) -> None:
    model = JobDashboardModel.from_store(tmp_path / "jobs.jsonl")
    state = model.upsert(_state())
    clone = model.duplicate(state.job_uuid)

    reloaded = JobDashboardModel.from_store(tmp_path / "jobs.jsonl")
    assert len(reloaded.jobs) == 2
    assert clone is not None
    assert clone.job_name.endswith("_copy")


def test_job_dashboard_model_refresh_cancel_download_and_tail(tmp_path: Path) -> None:
    model = JobDashboardModel(jobs=[_state()])
    profile = _profile()
    transport = MockRemoteTransport()
    transport.command_outputs["squeue -h -j 12345 -o %T"] = RemoteCommandResult(("squeue",), 0, "RUNNING\n", "")
    transport.command_outputs["tail -n 120 /remote/water_opt/water_opt.log"] = RemoteCommandResult(("tail",), 0, "SCF Done\n", "")
    transport.files["/remote/water_opt/water_opt.log"] = "SCF Done\n"

    refreshed = model.refresh_status(model.jobs[0].job_uuid, profile, transport)
    assert refreshed is not None and refreshed.status == RemoteJobStatus.RUNNING
    assert model.tail_log(model.jobs[0].job_uuid, profile, transport, lines=120) == "SCF Done\n"
    files = model.download(model.jobs[0].job_uuid, profile, transport, tmp_path / "download")
    assert any(path.name == "water_opt.log" for path in files)
    cancelled = model.cancel(model.jobs[0].job_uuid, profile, transport)
    assert cancelled is not None and cancelled.status in {RemoteJobStatus.CANCELLED, RemoteJobStatus.FAILED}
