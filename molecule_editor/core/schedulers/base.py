from __future__ import annotations

"""Scheduler backend protocol and factory."""

from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType


class SchedulerStatus(str, Enum):
    UNKNOWN = "unknown"
    QUEUED = "queued"
    RUNNING = "running"
    FINISHED = "finished"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class SchedulerStatusSnapshot:
    status: SchedulerStatus
    raw: str = ""
    message: str = ""


class SchedulerBackend(Protocol):
    scheduler_type: SchedulerType

    def submit_command(self, submit_script: str) -> tuple[str, ...]: ...
    def status_command(self, job_id: str) -> tuple[str, ...]: ...
    def cancel_command(self, job_id: str) -> tuple[str, ...]: ...
    def tail_command(self, remote_log_path: str, *, lines: int = 80) -> tuple[str, ...]: ...
    def submit_script(self, *, profile: RemoteProfile, program_id: str, input_path: str, log_path: str, job_name: str) -> str: ...
    def parse_submit_job_id(self, stdout: str, stderr: str = "") -> str: ...
    def parse_status(self, stdout: str, stderr: str = "") -> SchedulerStatusSnapshot: ...


def scheduler_for_profile(profile: RemoteProfile) -> SchedulerBackend:
    from molecule_editor.core.schedulers.shell import ShellScheduler
    from molecule_editor.core.schedulers.slurm import SlurmScheduler
    from molecule_editor.core.schedulers.pbs import PbsScheduler

    if profile.scheduler == SchedulerType.SLURM:
        return SlurmScheduler()
    if profile.scheduler == SchedulerType.PBS:
        return PbsScheduler()
    return ShellScheduler()
