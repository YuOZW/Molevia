from molecule_editor.core.remote_profiles import RemoteProfile
from molecule_editor.core.schedulers.pbs import PbsScheduler
from molecule_editor.core.schedulers.base import SchedulerStatus


def test_pbs_script_and_parse_submit() -> None:
    profile = RemoteProfile(
        name="pbs",
        host="cluster",
        scheduler="pbs",
        queue="workq",
        cores=8,
        memory_gb=16,
        walltime="12:00:00",
        program_commands={"gaussian": "g16 < {input} > {log}"},
    )
    scheduler = PbsScheduler()
    script = scheduler.submit_script(
        profile=profile,
        program_id="gaussian",
        input_path="/work/water/water.gjf",
        log_path="/work/water/water.log",
        job_name="water",
    )
    assert "#PBS -N water" in script
    assert "#PBS -q workq" in script
    assert "g16" in script
    assert scheduler.submit_command("submit.sh") == ("qsub", "submit.sh")
    assert scheduler.parse_submit_job_id("12345.cluster\n") == "12345.cluster"
    qstat = "12345.cluster user workq water 0 Q\n"
    assert scheduler.parse_status(qstat).status == SchedulerStatus.QUEUED
