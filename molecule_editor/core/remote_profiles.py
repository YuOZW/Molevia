from __future__ import annotations

"""Serializable remote-computation profile models.

Profiles describe *where* and *how* a remote job should run.  They do not store
passwords or private key material.  Molevia expects users to rely on OpenSSH
configuration, ssh-agent, or equivalent OS-level credential handling.
"""

from dataclasses import asdict, dataclass, field
from enum import Enum
import json
from pathlib import Path
from typing import Mapping

from molecule_editor.core.program_registry import normalize_program_id, program_registry
from molecule_editor.core.remote_paths import sanitize_remote_name


class SchedulerType(str, Enum):
    SHELL = "shell"
    SLURM = "slurm"
    PBS = "pbs"


def _normalize_scheduler(value: SchedulerType | str) -> SchedulerType:
    if isinstance(value, SchedulerType):
        return value
    text = str(value or "").strip().lower()
    aliases = {"bash": "shell", "local-shell": "shell", "slurm": "slurm", "sbatch": "slurm", "pbs": "pbs", "qsub": "pbs"}
    return SchedulerType(aliases.get(text, text or "shell"))


@dataclass(frozen=True)
class RemoteProfile:
    """Connection and scheduler defaults for one remote execution target."""

    name: str = "default"
    host: str = ""
    user: str = ""
    port: int = 22
    remote_workdir: str = "~/molevia_jobs"
    scheduler: SchedulerType = SchedulerType.SLURM
    queue: str = ""
    partition: str = ""
    account: str = ""
    cores: int = 8
    memory_gb: int = 16
    walltime: str = "24:00:00"
    environment_lines: tuple[str, ...] = ()
    program_commands: Mapping[str, str] = field(default_factory=dict)
    formchk_command: str = "formchk {chk} {fchk}"
    cubegen_command: str = "cubegen 0 {request} {fchk} {cube} {grid}"
    result_patterns: tuple[str, ...] = ("*.log", "*.out", "*.err", "*.fchk", "*.fch", "*.cube", "*.cub", "*.chk")

    def __post_init__(self) -> None:
        object.__setattr__(self, "scheduler", _normalize_scheduler(self.scheduler))
        object.__setattr__(self, "port", int(self.port or 22))
        object.__setattr__(self, "cores", max(1, int(self.cores or 1)))
        object.__setattr__(self, "memory_gb", max(1, int(self.memory_gb or 1)))
        normalized_commands = {normalize_program_id(k): str(v) for k, v in dict(self.program_commands or {}).items() if str(k).strip()}
        object.__setattr__(self, "program_commands", normalized_commands)
        object.__setattr__(self, "environment_lines", tuple(str(x).rstrip() for x in self.environment_lines if str(x).strip()))
        object.__setattr__(self, "result_patterns", tuple(str(x).strip() for x in self.result_patterns if str(x).strip()))

    @property
    def safe_name(self) -> str:
        return sanitize_remote_name(self.name or self.host or "remote")

    @property
    def ssh_target(self) -> str:
        if not self.host:
            return ""
        return f"{self.user}@{self.host}" if self.user else self.host

    @property
    def has_connection_target(self) -> bool:
        return bool(self.host.strip())

    def command_for(self, program: str) -> str:
        pid = normalize_program_id(program)
        if pid in self.program_commands and self.program_commands[pid].strip():
            return self.program_commands[pid].strip()
        defaults = {
            "gaussian": "g16 < {input} > {log}",
            "xtb": "xtb {input} --opt > {log}",
            "psi4": "psi4 {input} {log}",
            "lammps": "lmp -in {input} > {log}",
        }
        return defaults.get(pid, "bash {input} > {log}")

    def validate_for_program(self, program: str) -> list[str]:
        issues: list[str] = []
        pid = normalize_program_id(program)
        cap = program_registry().get(pid)
        if cap is None:
            issues.append(f"Unknown program: {program}")
        elif not cap.can_run_remote:
            issues.append(f"{cap.display_name} is not marked as remote-runnable in ProgramRegistry.")
        if not self.has_connection_target:
            issues.append("Remote host is empty.")
        if self.scheduler not in {SchedulerType.SHELL, SchedulerType.SLURM, SchedulerType.PBS}:
            issues.append(f"Unsupported scheduler: {self.scheduler}")
        if not self.command_for(pid):
            issues.append(f"Program command for {pid} is empty.")
        return issues

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["scheduler"] = self.scheduler.value
        data["program_commands"] = dict(self.program_commands)
        data["formchk_command"] = self.formchk_command
        data["cubegen_command"] = self.cubegen_command
        data["environment_lines"] = list(self.environment_lines)
        data["result_patterns"] = list(self.result_patterns)
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> "RemoteProfile":
        return cls(
            name=str(data.get("name", "default")),
            host=str(data.get("host", "")),
            user=str(data.get("user", "")),
            port=int(data.get("port", 22) or 22),
            remote_workdir=str(data.get("remote_workdir", "~/molevia_jobs")),
            scheduler=_normalize_scheduler(data.get("scheduler", "slurm")),
            queue=str(data.get("queue", "")),
            partition=str(data.get("partition", "")),
            account=str(data.get("account", "")),
            cores=int(data.get("cores", 8) or 8),
            memory_gb=int(data.get("memory_gb", 16) or 16),
            walltime=str(data.get("walltime", "24:00:00")),
            environment_lines=tuple(data.get("environment_lines", ()) or ()),
            program_commands=dict(data.get("program_commands", {}) or {}),
            formchk_command=str(data.get("formchk_command", "formchk {chk} {fchk}")),
            cubegen_command=str(data.get("cubegen_command", "cubegen 0 {request} {fchk} {cube} {grid}")),
            result_patterns=tuple(data.get("result_patterns", ()) or ()),
        )


def default_remote_profile() -> RemoteProfile:
    return RemoteProfile(
        name="default-slurm",
        host="cluster.example.jp",
        user="",
        scheduler=SchedulerType.SLURM,
        environment_lines=("module load gaussian",),
        program_commands={"gaussian": "g16 < {input} > {log}"},
        formchk_command="formchk {chk} {fchk}",
        cubegen_command="cubegen 0 {request} {fchk} {cube} {grid}",
    )


def save_remote_profiles(profiles: list[RemoteProfile], path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {"profiles": [profile.to_dict() for profile in profiles]}
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def load_remote_profiles(path: str | Path) -> list[RemoteProfile]:
    src = Path(path)
    data = json.loads(src.read_text(encoding="utf-8"))
    return [RemoteProfile.from_dict(item) for item in data.get("profiles", [])]
