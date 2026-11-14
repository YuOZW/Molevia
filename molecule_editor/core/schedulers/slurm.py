from __future__ import annotations

import re

from molecule_editor.core.remote_paths import export_lines, shell_quote
import posixpath


def remote_dirname(path: str) -> str:
    return posixpath.dirname(str(path)) or "."
from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType
from molecule_editor.core.schedulers.base import SchedulerStatus, SchedulerStatusSnapshot


class SlurmScheduler:
    scheduler_type = SchedulerType.SLURM

    def submit_command(self, submit_script: str) -> tuple[str, ...]:
        return ("sbatch", submit_script)

    def status_command(self, job_id: str) -> tuple[str, ...]:
        return ("squeue", "-h", "-j", str(job_id), "-o", "%T")

    def cancel_command(self, job_id: str) -> tuple[str, ...]:
        return ("scancel", str(job_id))

    def tail_command(self, remote_log_path: str, *, lines: int = 80) -> tuple[str, ...]:
        return ("tail", "-n", str(int(lines)), remote_log_path)

    def submit_script(self, *, profile: RemoteProfile, program_id: str, input_path: str, log_path: str, job_name: str) -> str:
        command = profile.command_for(program_id).format(input=shell_quote(input_path), log=shell_quote(log_path), cores=profile.cores)
        lines = [
            "#!/usr/bin/env bash",
            f"#SBATCH --job-name={job_name}",
            f"#SBATCH --cpus-per-task={profile.cores}",
            f"#SBATCH --mem={profile.memory_gb}G",
            f"#SBATCH --time={profile.walltime}",
        ]
        if profile.partition:
            lines.append(f"#SBATCH --partition={profile.partition}")
        if profile.queue:
            lines.append(f"#SBATCH --qos={profile.queue}")
        if profile.account:
            lines.append(f"#SBATCH --account={profile.account}")
        lines.extend(["set -euo pipefail", f"cd {shell_quote(remote_dirname(input_path))}", *profile.environment_lines, command])
        return export_lines(lines)

    def parse_submit_job_id(self, stdout: str, stderr: str = "") -> str:
        text = f"{stdout}\n{stderr}"
        match = re.search(r"Submitted batch job\s+(\S+)", text)
        return match.group(1) if match else ""

    def parse_status(self, stdout: str, stderr: str = "") -> SchedulerStatusSnapshot:
        text = (stdout or stderr or "").strip().upper()
        if not text:
            return SchedulerStatusSnapshot(SchedulerStatus.FINISHED, raw=stdout or stderr, message="job not present in squeue")
        first = text.splitlines()[0].strip()
        if first in {"RUNNING", "COMPLETING", "CONFIGURING"}:
            return SchedulerStatusSnapshot(SchedulerStatus.RUNNING, raw=stdout)
        if first in {"PENDING", "SUSPENDED"}:
            return SchedulerStatusSnapshot(SchedulerStatus.QUEUED, raw=stdout)
        if first in {"COMPLETED"}:
            return SchedulerStatusSnapshot(SchedulerStatus.FINISHED, raw=stdout)
        if first in {"CANCELLED", "TIMEOUT"}:
            return SchedulerStatusSnapshot(SchedulerStatus.CANCELLED, raw=stdout)
        if first in {"FAILED", "NODE_FAIL", "OUT_OF_MEMORY"}:
            return SchedulerStatusSnapshot(SchedulerStatus.FAILED, raw=stdout)
        return SchedulerStatusSnapshot(SchedulerStatus.UNKNOWN, raw=stdout or stderr, message=first)
