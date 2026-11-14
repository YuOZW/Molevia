from molecule_editor.core.schedulers.base import SchedulerStatus
from molecule_editor.core.schedulers.pbs import PbsScheduler
from molecule_editor.core.schedulers.slurm import SlurmScheduler
from molecule_editor.gui.job_dashboard_model import status_label
from molecule_editor.core.remote_jobs import RemoteJobStatus


def test_slurm_and_pbs_status_mapping_examples() -> None:
    slurm = SlurmScheduler()
    pbs = PbsScheduler()

    assert slurm.parse_status("RUNNING\n").status == SchedulerStatus.RUNNING
    assert slurm.parse_status("PENDING\n").status == SchedulerStatus.QUEUED
    assert pbs.parse_status("R\n").status == SchedulerStatus.RUNNING
    assert pbs.parse_status("Q\n").status == SchedulerStatus.QUEUED


def test_dashboard_status_label_keeps_user_facing_labels() -> None:
    assert status_label(RemoteJobStatus.QUEUED) == "待機中"
    assert status_label("running") == "実行中"
