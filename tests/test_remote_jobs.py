from pathlib import Path

from molecule_editor.core.remote_jobs import RemoteJobState, RemoteJobStatus, load_remote_job_state, save_remote_job_state


def test_remote_job_state_transitions_and_roundtrip(tmp_path: Path) -> None:
    state = RemoteJobState(job_name="water_opt", program_id="Gaussian", profile_name="cluster", scheduler="slurm")
    assert state.program_id == "gaussian"
    state.transition(RemoteJobStatus.STAGED, "ready")
    assert state.status == RemoteJobStatus.STAGED
    state.mark_submitted("12345")
    assert state.remote_job_id == "12345"
    assert state.status == RemoteJobStatus.SUBMITTED
    assert state.submitted_at

    path = tmp_path / "state.json"
    save_remote_job_state(state, path)
    loaded = load_remote_job_state(path)
    assert loaded.job_uuid == state.job_uuid
    assert loaded.status == RemoteJobStatus.SUBMITTED
    assert loaded.remote_job_id == "12345"
