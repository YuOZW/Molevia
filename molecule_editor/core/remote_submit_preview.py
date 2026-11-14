from __future__ import annotations

"""Remote submit preview and validation helpers.

This module is GUI-free.  It is used by the calculation setup dialog before a
remote submission and by tests to verify generated input/script/path payloads.
"""

from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Mapping

from molecule_editor.core.calculation_input import CalculationInput, Program
from molecule_editor.core.program_registry import normalize_program_id
from molecule_editor.core.remote_jobs import RemoteJobPackage
from molecule_editor.core.remote_paths import shell_quote
from molecule_editor.core.remote_profiles import RemoteProfile
from molecule_editor.core.remote_workflows import build_remote_job_package


@dataclass(frozen=True)
class RemoteSubmitPreview:
    program_id: str
    profile_name: str
    scheduler: str
    job_name: str
    input_filename: str
    remote_job_dir: str
    remote_input_path: str
    remote_submit_script_path: str
    remote_log_path: str
    input_text: str
    submit_script_text: str
    extra_files: Mapping[str, str]
    upload_files: tuple[str, ...]
    validation_issues: tuple[str, ...] = ()
    user_script_override: str = ""
    dirty: bool = False

    @property
    def script_for_submission(self) -> str:
        return self.user_script_override if self.dirty and self.user_script_override else self.submit_script_text

    @property
    def remote_cd_command(self) -> str:
        return "cd " + shell_quote(self.remote_job_dir)

    @property
    def submit_command(self) -> tuple[str, ...]:
        if self.scheduler == "slurm":
            return ("sbatch", self.remote_submit_script_path)
        if self.scheduler == "pbs":
            return ("qsub", self.remote_submit_script_path)
        return ("bash", self.remote_submit_script_path)

    @property
    def is_ready(self) -> bool:
        return not self.validation_issues and bool(self.input_text.strip()) and bool(self.script_for_submission.strip())

    def with_user_script(self, script_text: str) -> "RemoteSubmitPreview":
        return replace(self, user_script_override=str(script_text), dirty=True)

    def to_display_sections(self) -> dict[str, str]:
        extras = []
        for name, text in self.extra_files.items():
            extras.append(f"# ---- {name} ----\n{text.rstrip()}\n")
        return {
            "summary": self.summary_text(),
            "input": self.input_text,
            "submit_script": self.script_for_submission,
            "extra_files": "\n".join(extras),
        }

    def summary_text(self) -> str:
        lines = [
            f"program: {self.program_id}",
            f"profile: {self.profile_name}",
            f"scheduler: {self.scheduler}",
            f"job: {self.job_name}",
            f"remote dir: {self.remote_job_dir}",
            f"input: {self.remote_input_path}",
            f"submit script: {self.remote_submit_script_path}",
            f"log: {self.remote_log_path}",
            "upload files: " + ", ".join(self.upload_files),
        ]
        if self.validation_issues:
            lines.append("validation issues:")
            lines.extend("  - " + issue for issue in self.validation_issues)
        if self.dirty:
            lines.append("submit script: user edited")
        return "\n".join(lines)


def _program_id(calc: CalculationInput) -> str:
    return normalize_program_id(calc.program.value if isinstance(calc.program, Program) else calc.program)


def preview_from_package(package: RemoteJobPackage, profile: RemoteProfile, *, validation_issues: list[str] | None = None) -> RemoteSubmitPreview:
    upload_files = tuple(package.file_payloads().keys())
    return RemoteSubmitPreview(
        program_id=package.program_id,
        profile_name=profile.name,
        scheduler=package.scheduler,
        job_name=package.job_name,
        input_filename=package.input_filename,
        remote_job_dir=package.remote_paths.remote_job_dir,
        remote_input_path=package.remote_paths.input_file,
        remote_submit_script_path=package.remote_paths.submit_script,
        remote_log_path=package.remote_paths.primary_log_file,
        input_text=package.input_text,
        submit_script_text=package.submit_script_text,
        extra_files=dict(package.extra_files),
        upload_files=upload_files,
        validation_issues=tuple(validation_issues or ()),
    )


def build_remote_submit_preview(calc: CalculationInput, profile: RemoteProfile) -> RemoteSubmitPreview:
    """Build a remote-submission preview.

    Unlike direct submission, this helper returns validation issues as part of a
    preview whenever possible.  It raises only for unexpected writer errors.
    """

    issues = list(profile.validate_for_program(_program_id(calc)))
    try:
        package = build_remote_job_package(calc, profile)
    except ValueError as exc:
        # build_remote_job_package validates the profile first.  For preview we
        # still want to show actionable information even when validation fails;
        # retry with a minimally valid host when possible would be misleading, so
        # return a shell with empty file contents and the error.
        issues.append(str(exc))
        job_name = str(getattr(calc, "title", "molevia_job") or "molevia_job").replace(" ", "_")
        program_id = _program_id(calc)
        remote_dir = str(PurePosixPath(profile.remote_workdir) / job_name)
        return RemoteSubmitPreview(
            program_id=program_id,
            profile_name=profile.name,
            scheduler=profile.scheduler.value,
            job_name=job_name,
            input_filename="",
            remote_job_dir=remote_dir,
            remote_input_path="",
            remote_submit_script_path=str(PurePosixPath(remote_dir) / "submit.sh"),
            remote_log_path=str(PurePosixPath(remote_dir) / f"{job_name}.log"),
            input_text="",
            submit_script_text="",
            extra_files={},
            upload_files=(),
            validation_issues=tuple(dict.fromkeys(issues)),
        )
    return preview_from_package(package, profile, validation_issues=issues)


__all__ = [
    "RemoteSubmitPreview",
    "build_remote_submit_preview",
    "preview_from_package",
]
