from molecule_editor.core.remote_profiles import RemoteProfile
from molecule_editor.core.schedulers.slurm import SlurmScheduler
from molecule_editor.core.schedulers.base import SchedulerStatus


def test_slurm_script_and_parse_submit() -> None:
    profile = RemoteProfile(
        name="slurm",
        host="cluster",
        scheduler="slurm",
        partition="short",
        account="proj",
        cores=16,
        memory_gb=32,
        walltime="02:00:00",
        environment_lines=("module load gaussian",),
        program_commands={"gaussian": "g16 < {input} > {log}"},
    )
    scheduler = SlurmScheduler()
    script = scheduler.submit_script(
        profile=profile,
        program_id="gaussian",
        input_path="/work/water/water.gjf",
        log_path="/work/water/water.log",
        job_name="water",
    )
    assert "#SBATCH --job-name=water" in script
    assert "#SBATCH --partition=short" in script
    assert "module load gaussian" in script
    assert "g16" in script
    assert scheduler.submit_command("submit.sh") == ("sbatch", "submit.sh")
    assert scheduler.parse_submit_job_id("Submitted batch job 98765\n") == "98765"
    assert scheduler.parse_status("RUNNING\n").status == SchedulerStatus.RUNNING
    assert scheduler.parse_status("PENDING\n").status == SchedulerStatus.QUEUED
