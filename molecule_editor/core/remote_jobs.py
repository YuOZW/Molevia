from __future__ import annotations

"""Remote job package and state models.

These dataclasses are intentionally GUI-free.  They are the foundation for
Stage 14's Job Dashboard and can already be used by tests or scripts to create a
mock Gaussian remote workflow.
"""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
import json
from pathlib import Path
from typing import Iterable, Mapping
from uuid import uuid4

from molecule_editor.core.program_registry import normalize_program_id
from molecule_editor.core.remote_paths import RemotePathSet, sanitize_remote_name


class RemoteJobStatus(str, Enum):
    CREATED = "created"
    STAGED = "staged"
    UPLOADING = "uploading"
    SUBMITTED = "submitted"
    QUEUED = "queued"
    RUNNING = "running"
    CANCEL_REQUESTED = "cancel_requested"
    CANCELLED = "cancelled"
    FINISHED = "finished"
    FAILED = "failed"
    DOWNLOADING = "downloading"
    IMPORTED = "imported"


_TERMINAL = {RemoteJobStatus.CANCELLED, RemoteJobStatus.FINISHED, RemoteJobStatus.FAILED, RemoteJobStatus.IMPORTED}


@dataclass(frozen=True)
class RemoteJobPackage:
    """Files and script content staged for one remote computation."""

    job_name: str
    program_id: str
    input_filename: str
    input_text: str
    submit_script_text: str
    scheduler: str
    remote_paths: RemotePathSet
    extra_files: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "program_id", normalize_program_id(self.program_id))
        object.__setattr__(self, "scheduler", str(self.scheduler).lower())
        object.__setattr__(self, "extra_files", dict(self.extra_files or {}))

    @property
    def safe_job_name(self) -> str:
        return sanitize_remote_name(self.job_name)

    def file_payloads(self) -> dict[str, str]:
        payloads = {self.input_filename: self.input_text, "submit.sh": self.submit_script_text}
        payloads.update(dict(self.extra_files))
        return payloads

    def write_local_stage(self, directory: str | Path) -> list[Path]:
        root = Path(directory)
        root.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        for rel, text in self.file_payloads().items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            written.append(path)
        return written


@dataclass
class RemoteJobState:
    """Serializable state for one remote job."""

    job_uuid: str = field(default_factory=lambda: uuid4().hex)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    job_name: str = ""
    program_id: str = ""
    profile_name: str = ""
    scheduler: str = ""
    remote_job_dir: str = ""
    local_stage_dir: str = ""
    remote_job_id: str = ""
    status: RemoteJobStatus = RemoteJobStatus.CREATED
    submitted_at: str = ""
    updated_at: str = ""
    last_message: str = ""
    downloaded_files: list[str] = field(default_factory=list)
    archived: bool = False
    source_job_uuid: str = ""
    local_result_dir: str = ""

    def __post_init__(self) -> None:
        self.program_id = normalize_program_id(self.program_id)
        self.scheduler = str(self.scheduler or "").lower()
        if isinstance(self.status, str):
            self.status = RemoteJobStatus(self.status)
        self.touch()

    @property
    def is_terminal(self) -> bool:
        return self.status in _TERMINAL

    def touch(self) -> None:
        self.updated_at = datetime.now(timezone.utc).isoformat()

    def transition(self, status: RemoteJobStatus | str, message: str = "") -> None:
        self.status = RemoteJobStatus(status)
        if message:
            self.last_message = message
        if self.status == RemoteJobStatus.SUBMITTED and not self.submitted_at:
            self.submitted_at = datetime.now(timezone.utc).isoformat()
        self.touch()

    def mark_submitted(self, remote_job_id: str, message: str = "") -> None:
        self.remote_job_id = str(remote_job_id).strip()
        self.transition(RemoteJobStatus.SUBMITTED, message or f"submitted as {self.remote_job_id}")

    def mark_downloaded(self, files: Iterable[str | Path]) -> None:
        self.downloaded_files = [str(p) for p in files]
        if self.downloaded_files:
            self.local_result_dir = str(Path(self.downloaded_files[0]).parent)
        self.transition(RemoteJobStatus.DOWNLOADING, f"downloaded {len(self.downloaded_files)} file(s)")

    def mark_archived(self, archived: bool = True) -> None:
        self.archived = bool(archived)
        self.touch()

    def mark_imported(self, files: Iterable[str | Path]) -> None:
        self.downloaded_files = [str(p) for p in files]
        self.transition(RemoteJobStatus.IMPORTED, f"import requested for {len(self.downloaded_files)} file(s)")

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["status"] = self.status.value
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> "RemoteJobState":
        return cls(
            job_uuid=str(data.get("job_uuid", "") or uuid4().hex),
            created_at=str(data.get("created_at", "") or datetime.now(timezone.utc).isoformat()),
            job_name=str(data.get("job_name", "")),
            program_id=str(data.get("program_id", "")),
            profile_name=str(data.get("profile_name", "")),
            scheduler=str(data.get("scheduler", "")),
            remote_job_dir=str(data.get("remote_job_dir", "")),
            local_stage_dir=str(data.get("local_stage_dir", "")),
            remote_job_id=str(data.get("remote_job_id", "")),
            status=RemoteJobStatus(str(data.get("status", "created"))),
            submitted_at=str(data.get("submitted_at", "")),
            updated_at=str(data.get("updated_at", "")),
            last_message=str(data.get("last_message", "")),
            downloaded_files=list(data.get("downloaded_files", []) or []),
            archived=bool(data.get("archived", False)),
            source_job_uuid=str(data.get("source_job_uuid", "")),
            local_result_dir=str(data.get("local_result_dir", "")),
        )


@dataclass(frozen=True)
class RemoteJobSubmission:
    command: tuple[str, ...]
    job_id: str = ""
    stdout: str = ""
    stderr: str = ""


def save_remote_job_state(state: RemoteJobState, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(state.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def load_remote_job_state(path: str | Path) -> RemoteJobState:
    return RemoteJobState.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
