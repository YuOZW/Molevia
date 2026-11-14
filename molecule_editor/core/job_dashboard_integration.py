from __future__ import annotations

"""Workflow-level helpers for calculation execution and Job Dashboard integration.

This module intentionally stays Qt-free.  The GUI uses it to keep local-run
profiles, remote scheduler presets, submit previews, dashboard state updates,
and result candidate detection in one testable layer.
"""

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Iterable, Mapping

from molecule_editor.core.calculation_input import CalculationInput, program_id as calculation_program_id
from molecule_editor.core.program_registry import normalize_program_id
from molecule_editor.core.preferences_runtime import remote_memory_gb
from molecule_editor.core.remote_jobs import RemoteJobPackage, RemoteJobState, RemoteJobStatus
from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType
from molecule_editor.core.remote_submit_preview import RemoteSubmitPreview, build_remote_submit_preview
from molecule_editor.core.remote_transport import RemoteTransport
from molecule_editor.core.remote_workflows import run_mockable_remote_workflow
from molecule_editor.gui.job_dashboard_model import JobDashboardModel
from molecule_editor.gui.job_result_importer import JobResultImportPlan, make_import_plan


@dataclass(frozen=True)
class LocalRunProfile:
    """Local execution defaults for one computational program.

    This is separate from :class:`RemoteProfile` because local execution uses a
    local executable and working directory rather than an SSH target.  It stores
    only reproducible command-line settings, never credentials.
    """

    name: str = "local"
    program_id: str = "xtb"
    executable: str = ""
    work_dir: str = ""
    command_template: str = "{executable} {input} > {log}"
    environment_lines: tuple[str, ...] = ()
    auto_load_results: bool = True
    result_patterns: tuple[str, ...] = ("*.log", "*.out", "*.xyz", "*.fchk", "*.cube")
    extra: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "program_id", normalize_program_id(self.program_id))
        object.__setattr__(self, "environment_lines", tuple(str(x).rstrip() for x in self.environment_lines if str(x).strip()))
        object.__setattr__(self, "result_patterns", tuple(str(x).strip() for x in self.result_patterns if str(x).strip()))
        object.__setattr__(self, "extra", dict(self.extra or {}))

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["environment_lines"] = list(self.environment_lines)
        data["result_patterns"] = list(self.result_patterns)
        data["extra"] = dict(self.extra)
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> "LocalRunProfile":
        return cls(
            name=str(data.get("name", "local")),
            program_id=str(data.get("program_id", data.get("program", "xtb"))),
            executable=str(data.get("executable", "")),
            work_dir=str(data.get("work_dir", "")),
            command_template=str(data.get("command_template", "{executable} {input} > {log}")),
            environment_lines=tuple(data.get("environment_lines", ()) or ()),
            auto_load_results=bool(data.get("auto_load_results", True)),
            result_patterns=tuple(data.get("result_patterns", ()) or ("*.log", "*.out", "*.xyz", "*.fchk", "*.cube")),
            extra=dict(data.get("extra", {}) or {}),
        )

    def preview_command(self, *, input_path: str | Path, log_path: str | Path, executable: str | None = None) -> str:
        exe = str(executable if executable is not None else self.executable).strip() or self.program_id
        return self.command_template.format(
            executable=exe,
            input=str(input_path),
            log=str(log_path),
            work_dir=self.work_dir,
            program=self.program_id,
        )


def default_local_run_profiles() -> list[LocalRunProfile]:
    return [
        LocalRunProfile(
            name="local-xtb",
            program_id="xtb",
            executable="xtb",
            command_template="{executable} {input} --opt > {log}",
            result_patterns=("xtbopt.xyz", "xtblast.xyz", "*.log", "*.out", "*.xyz"),
        ),
        LocalRunProfile(
            name="local-gaussian-shell",
            program_id="gaussian",
            executable="g16",
            command_template="{executable} < {input} > {log}",
            result_patterns=("*.log", "*.out", "*.fchk", "*.fch", "*.cube", "*.cub"),
        ),
    ]


def save_local_run_profiles(profiles: Iterable[LocalRunProfile], path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": 1, "profiles": [profile.to_dict() for profile in profiles]}
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def load_local_run_profiles(path: str | Path) -> list[LocalRunProfile]:
    source = Path(path)
    if not source.exists():
        return []
    data = json.loads(source.read_text(encoding="utf-8"))
    if isinstance(data, list):  # compatibility with early ad-hoc exports
        items = data
    else:
        items = data.get("profiles", [])
    return [LocalRunProfile.from_dict(item) for item in items]


def built_in_scheduler_profiles(*, defaults=None) -> list[RemoteProfile]:
    """Return safe scheduler presets, optionally seeded from Preferences.

    ``defaults`` is used only while constructing these transient templates.
    Persisted/imported :class:`RemoteProfile` objects are never rewritten when
    Preferences change.
    """

    if defaults is None:
        cores, memory_gb, walltime, queue = 8, 16, "24:00:00", ""
        shell_cores, shell_memory_gb, shell_walltime = 4, 8, "04:00:00"
    else:
        cores = max(1, int(getattr(defaults, "ncores", 8) or 8))
        memory_gb = remote_memory_gb(getattr(defaults, "memory", "16 GB"), default=16)
        walltime = str(getattr(defaults, "walltime", "24:00:00") or "24:00:00").strip()
        queue = str(getattr(defaults, "queue", "") or "").strip()
        shell_cores, shell_memory_gb, shell_walltime = cores, memory_gb, walltime

    common_commands = {
        "gaussian": "g16 < {input} > {log}",
        "xtb": "xtb {input} --opt > {log}",
        "psi4": "psi4 {input} {log}",
        "lammps": "lmp -in {input} > {log}",
    }
    return [
        RemoteProfile(
            name="slurm-template",
            host="cluster.example.jp",
            scheduler=SchedulerType.SLURM,
            remote_workdir="~/molevia_jobs",
            partition=queue,
            cores=cores,
            memory_gb=memory_gb,
            walltime=walltime,
            environment_lines=("module load gaussian",),
            program_commands=common_commands,
        ),
        RemoteProfile(
            name="pbs-template",
            host="cluster.example.jp",
            scheduler=SchedulerType.PBS,
            remote_workdir="~/molevia_jobs",
            queue=queue,
            cores=cores,
            memory_gb=memory_gb,
            walltime=walltime,
            environment_lines=("module load gaussian",),
            program_commands=common_commands,
        ),
        RemoteProfile(
            name="local-shell-template",
            host="localhost",
            scheduler=SchedulerType.SHELL,
            remote_workdir="~/molevia_jobs",
            cores=shell_cores,
            memory_gb=shell_memory_gb,
            walltime=shell_walltime,
            program_commands=common_commands,
        ),
    ]


def _candidate_paths_from_directory(directory: str | Path, patterns: Iterable[str] | None = None) -> list[Path]:
    root = Path(directory)
    if not root.exists():
        return []
    wanted = tuple(patterns or ("*.log", "*.out", "*.xyz", "*.fchk", "*.fch", "*.cube", "*.cub", "*.sdf", "*.mol", "*.chk", "*.err", "*.dat", "*.dump", "*.lammpstrj"))
    paths: list[Path] = []
    for pattern in wanted:
        for path in root.glob(pattern):
            if path.is_file() and path not in paths:
                paths.append(path)
    return sorted(paths, key=lambda p: (p.suffix.lower(), p.name.lower()))


def discover_output_candidates(
    directory_or_files: str | Path | Iterable[str | Path],
    *,
    program_id: str = "",
    patterns: Iterable[str] | None = None,
    max_auto_open_bytes: int | None = None,
) -> JobResultImportPlan:
    """Detect loadable output files and sidecars for local or remote jobs."""

    if isinstance(directory_or_files, (str, Path)):
        path = Path(directory_or_files)
        paths = _candidate_paths_from_directory(path, patterns) if path.is_dir() else [path]
    else:
        paths = [Path(item) for item in directory_or_files]
    kwargs = {"program_id": normalize_program_id(program_id) if program_id else ""}
    if max_auto_open_bytes is not None:
        kwargs["max_auto_open_bytes"] = int(max_auto_open_bytes)
    return make_import_plan(paths, **kwargs)


class JobDashboardIntegrationModel(JobDashboardModel):
    """Thin workflow façade over the persistence-aware Job Dashboard model."""

    @staticmethod
    def submit_preview(calc: CalculationInput, profile: RemoteProfile) -> RemoteSubmitPreview:
        return build_remote_submit_preview(calc, profile)

    def submit_fake_job(
        self,
        calc: CalculationInput,
        profile: RemoteProfile,
        transport: RemoteTransport,
        *,
        local_stage_dir: str | Path | None = None,
    ) -> tuple[RemoteJobPackage, RemoteJobState]:
        package, state = run_mockable_remote_workflow(calc, profile, transport, local_stage_dir=local_stage_dir)
        self.upsert(state)
        return package, state

    def transition_fake_job(self, job_uuid: str, status: RemoteJobStatus | str, message: str = "") -> RemoteJobState | None:
        state = self.get(job_uuid)
        if state is None:
            return None
        state.transition(status, message)
        return self.upsert(state)

    def output_candidates_for_job(self, job_uuid: str, *, patterns: Iterable[str] | None = None) -> JobResultImportPlan:
        state = self.get(job_uuid)
        if state is None:
            return discover_output_candidates([], program_id="")
        files: list[str | Path] = list(state.downloaded_files)
        if state.local_result_dir:
            files.extend(_candidate_paths_from_directory(state.local_result_dir, patterns))
        elif state.local_stage_dir:
            files.extend(_candidate_paths_from_directory(state.local_stage_dir, patterns))
        return discover_output_candidates(files, program_id=state.program_id, patterns=patterns)

    def register_local_job_candidates(
        self,
        *,
        job_name: str,
        program_id: str,
        local_result_dir: str | Path,
        status: RemoteJobStatus | str = RemoteJobStatus.FINISHED,
    ) -> RemoteJobState:
        pid = normalize_program_id(program_id)
        state = RemoteJobState(
            job_name=job_name,
            program_id=pid,
            profile_name="local",
            scheduler="shell",
            remote_job_dir="",
            local_stage_dir=str(local_result_dir),
            local_result_dir=str(local_result_dir),
        )
        plan = discover_output_candidates(local_result_dir, program_id=pid)
        state.downloaded_files = list(plan.all_files)
        state.transition(status, f"registered {len(plan.loadable_files)} loadable result file(s)")
        return self.upsert(state)


def program_id_for_calculation(calc: CalculationInput) -> str:
    return normalize_program_id(calculation_program_id(calc.program))


__all__ = [
    "LocalRunProfile",
    "JobDashboardIntegrationModel",
    "built_in_scheduler_profiles",
    "default_local_run_profiles",
    "discover_output_candidates",
    "load_local_run_profiles",
    "program_id_for_calculation",
    "save_local_run_profiles",
]
