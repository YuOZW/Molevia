from __future__ import annotations

import re

from molecule_editor.core.remote_paths import export_lines, shell_quote
import posixpath


def remote_dirname(path: str) -> str:
    return posixpath.dirname(str(path)) or "."
from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType
from molecule_editor.core.schedulers.base import SchedulerStatus, SchedulerStatusSnapshot


class PbsScheduler:
    scheduler_type = SchedulerType.PBS

    def submit_command(self, submit_script: str) -> tuple[str, ...]:
        return ("qsub", submit_script)

    def status_command(self, job_id: str) -> tuple[str, ...]:
        return ("qstat", str(job_id))

    def cancel_command(self, job_id: str) -> tuple[str, ...]:
        return ("qdel", str(job_id))

    def tail_command(self, remote_log_path: str, *, lines: int = 80) -> tuple[str, ...]:
        return ("tail", "-n", str(int(lines)), remote_log_path)

    def submit_script(self, *, profile: RemoteProfile, program_id: str, input_path: str, log_path: str, job_name: str) -> str:
        command = profile.command_for(program_id).format(input=shell_quote(input_path), log=shell_quote(log_path), cores=profile.cores)
        lines = [
            "#!/usr/bin/env bash",
            f"#PBS -N {job_name}",
            f"#PBS -l select=1:ncpus={profile.cores}:mem={profile.memory_gb}gb",
            f"#PBS -l walltime={profile.walltime}",
        ]
        if profile.queue:
            lines.append(f"#PBS -q {profile.queue}")
        if profile.account:
            lines.append(f"#PBS -A {profile.account}")
        lines.extend(["set -euo pipefail", f"cd {shell_quote(remote_dirname(input_path))}", *profile.environment_lines, command])
        return export_lines(lines)

    def parse_submit_job_id(self, stdout: str, stderr: str = "") -> str:
        text = (stdout or stderr or "").strip()
        match = re.search(r"(\d+(?:[.][A-Za-z0-9_.-]+)?)", text)
        return match.group(1) if match else ""

    def parse_status(self, stdout: str, stderr: str = "") -> SchedulerStatusSnapshot:
        text = stdout or stderr or ""
        if not text.strip():
            return SchedulerStatusSnapshot(SchedulerStatus.FINISHED, raw=text, message="job not present in qstat")
        # qstat usually has a one-letter state in the final column: Q/R/C/E/H.
        tokens = text.split()
        state = ""
        for token in reversed(tokens):
            if token in {"Q", "R", "C", "E", "H", "W", "S", "T"}:
                state = token
                break
        mapping = {
            "Q": SchedulerStatus.QUEUED,
            "H": SchedulerStatus.QUEUED,
            "W": SchedulerStatus.QUEUED,
            "R": SchedulerStatus.RUNNING,
            "S": SchedulerStatus.RUNNING,
            "T": SchedulerStatus.RUNNING,
            "C": SchedulerStatus.FINISHED,
            "E": SchedulerStatus.FAILED,
        }
        return SchedulerStatusSnapshot(mapping.get(state, SchedulerStatus.UNKNOWN), raw=text, message=state)
