import sys
from pathlib import Path

from PySide6 import QtWidgets

from molecule_editor.core.remote_jobs import RemoteJobState
from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType
from molecule_editor.core.remote_transport import MockRemoteTransport
from molecule_editor.gui.job_dashboard import RemoteJobDashboardDialog
from molecule_editor.gui.job_dashboard_model import JobDashboardModel
from molecule_editor.gui.job_result_importer import make_import_plan


def _app():
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication(sys.argv[:1])
    return app


def test_job_result_import_plan_filters_loadable_files(tmp_path: Path) -> None:
    log = tmp_path / "job.log"
    err = tmp_path / "job.err"
    chk = tmp_path / "job.chk"
    log.write_text("done", encoding="utf-8")
    err.write_text("", encoding="utf-8")
    chk.write_text("binary-ish", encoding="utf-8")

    plan = make_import_plan([log, err, chk])

    assert plan.has_loadable_files
    assert str(log) in plan.loadable_files
    assert str(err) not in plan.loadable_files
    assert plan.preferred_file == str(log)


def test_remote_job_dashboard_dialog_uses_model_with_mock_transport() -> None:
    _app()
    state = RemoteJobState(job_name="water", program_id="gaussian", profile_name="test", scheduler="slurm", remote_job_dir="/remote/water")
    state.mark_submitted("12345")
    model = JobDashboardModel(jobs=[state])
    profile = RemoteProfile(name="test", host="cluster.local", scheduler=SchedulerType.SLURM)
    dialog = RemoteJobDashboardDialog(model=model, profiles=[profile], transport_factory=MockRemoteTransport)
    try:
        assert dialog.table.rowCount() == 1
        dialog.table.selectRow(0)
        assert dialog.selected_state() is state
        dialog.refresh_selected_status()
        assert model.jobs[0].status.value in {"running", "queued", "submitted", "finished"}
    finally:
        dialog.close()
