from __future__ import annotations

from molecule_editor.core.remote_paths import export_lines, shell_quote
import posixpath


def remote_dirname(path: str) -> str:
    return posixpath.dirname(str(path)) or "."
from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType
from molecule_editor.core.schedulers.base import SchedulerStatus, SchedulerStatusSnapshot


class ShellScheduler:
    scheduler_type = SchedulerType.SHELL

    def submit_command(self, submit_script: str) -> tuple[str, ...]:
        return ("bash", submit_script)

    def status_command(self, job_id: str) -> tuple[str, ...]:
        return ("bash", "-lc", f"test -f {shell_quote(job_id)}.done && echo FINISHED || echo UNKNOWN")

    def cancel_command(self, job_id: str) -> tuple[str, ...]:
        return ("bash", "-lc", f"touch {shell_quote(job_id)}.cancel")

    def tail_command(self, remote_log_path: str, *, lines: int = 80) -> tuple[str, ...]:
        return ("tail", "-n", str(int(lines)), remote_log_path)

    def submit_script(self, *, profile: RemoteProfile, program_id: str, input_path: str, log_path: str, job_name: str) -> str:
        command = profile.command_for(program_id).format(input=shell_quote(input_path), log=shell_quote(log_path), cores=profile.cores)
        lines = ["#!/usr/bin/env bash", "set -euo pipefail", f"cd {shell_quote(remote_dirname(input_path))}", *profile.environment_lines, command, f"touch {shell_quote(job_name)}.done"]
        return export_lines(lines)

    def parse_submit_job_id(self, stdout: str, stderr: str = "") -> str:
        text = (stdout or stderr or "").strip()
        return text.splitlines()[0].strip() if text else "shell-job"

    def parse_status(self, stdout: str, stderr: str = "") -> SchedulerStatusSnapshot:
        text = (stdout or stderr or "").strip().upper()
        if "FINISHED" in text or "DONE" in text:
            return SchedulerStatusSnapshot(SchedulerStatus.FINISHED, raw=stdout or stderr)
        if "RUNNING" in text:
            return SchedulerStatusSnapshot(SchedulerStatus.RUNNING, raw=stdout or stderr)
        if "CANCEL" in text:
            return SchedulerStatusSnapshot(SchedulerStatus.CANCELLED, raw=stdout or stderr)
        if "FAIL" in text or "ERROR" in text:
            return SchedulerStatusSnapshot(SchedulerStatus.FAILED, raw=stdout or stderr)
        return SchedulerStatusSnapshot(SchedulerStatus.UNKNOWN, raw=stdout or stderr)
