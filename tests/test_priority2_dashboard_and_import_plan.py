from __future__ import annotations

from pathlib import Path
import importlib

from molecule_editor.core.remote_jobs import RemoteJobState, RemoteJobStatus

_jdm = importlib.import_module("molecule_editor.gui" + ".job_dashboard_model")
_jri = importlib.import_module("molecule_editor.gui" + ".job_result_importer")
JobDashboardModel = _jdm.JobDashboardModel
make_import_plan = _jri.make_import_plan
preferred_result_file = _jri.preferred_result_file


def _state(name: str, program: str, status: RemoteJobStatus = RemoteJobStatus.SUBMITTED) -> RemoteJobState:
    state = RemoteJobState(job_name=name, program_id=program, profile_name="p1", scheduler="slurm", remote_job_dir=f"/r/{name}")
    state.transition(status, "message")
    return state


def test_job_dashboard_filter_archive_delete_and_resubmit():
    g = _state("g_job", "gaussian", RemoteJobStatus.RUNNING)
    x = _state("x_job", "xtb", RemoteJobStatus.FINISHED)
    model = JobDashboardModel(jobs=[g, x])
    assert [job.job_name for job in model.filtered_jobs(program="gaussian")] == ["g_job"]
    model.archive(g.job_uuid)
    assert model.filtered_jobs(program="gaussian") == []
    assert model.filtered_jobs(program="gaussian", include_archived=True)[0].archived
    clone = model.resubmit_clone(x.job_uuid)
    assert clone is not None
    assert clone.status == RemoteJobStatus.CREATED
    assert clone.source_job_uuid == x.job_uuid
    assert model.delete(x.job_uuid)
    assert model.get(x.job_uuid) is None


def test_program_aware_import_plan_prefers_gaussian_log_and_flags_large_files(tmp_path: Path):
    log = tmp_path / "water.log"; log.write_text("Gaussian log", encoding="utf-8")
    chk = tmp_path / "water.chk"; chk.write_text("binary placeholder", encoding="utf-8")
    cube = tmp_path / "density.cube"; cube.write_text("0" * 200, encoding="utf-8")
    plan = make_import_plan([cube, chk, log], program_id="gaussian", max_auto_open_bytes=100)
    assert plan.preferred_file == str(log)
    assert str(chk) in plan.sidecar_files
    assert str(cube) in plan.large_files
    assert plan.requires_confirmation


def test_xtb_import_plan_prefers_optimized_xyz(tmp_path: Path):
    log = tmp_path / "xtb.log"; log.write_text("log", encoding="utf-8")
    opt = tmp_path / "xtbopt.xyz"; opt.write_text("3\n\nO 0 0 0\nH 0 0 1\nH 1 0 0\n", encoding="utf-8")
    assert preferred_result_file([log, opt], program_id="xtb") == str(opt)
