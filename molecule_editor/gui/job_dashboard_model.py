from __future__ import annotations

"""Qt-free state model for the remote Job Dashboard.

The dashboard GUI is deliberately thin: this module owns row conversion,
state persistence, and workflow operations.  It can be tested with the
MockRemoteTransport without an SSH server or a QApplication.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from molecule_editor.core.job_store import RemoteJobStore
from molecule_editor.core.remote_jobs import RemoteJobState, RemoteJobStatus
from molecule_editor.core.remote_profiles import RemoteProfile
from molecule_editor.core.remote_transport import RemoteTransport
from molecule_editor.core.remote_workflows import (
    cancel_remote_job,
    download_remote_results,
    refresh_remote_job_status,
    tail_remote_log,
)


@dataclass(frozen=True)
class JobDashboardRow:
    job_uuid: str
    job_name: str
    program: str
    profile: str
    scheduler: str
    status: str
    remote_job_id: str
    remote_dir: str
    submitted_at: str
    elapsed: str
    last_message: str
    archived: bool = False


_STATUS_LABELS = {
    RemoteJobStatus.CREATED: "作成済み",
    RemoteJobStatus.STAGED: "ステージ済み",
    RemoteJobStatus.UPLOADING: "アップロード中",
    RemoteJobStatus.SUBMITTED: "投入済み",
    RemoteJobStatus.QUEUED: "待機中",
    RemoteJobStatus.RUNNING: "実行中",
    RemoteJobStatus.CANCEL_REQUESTED: "停止要求中",
    RemoteJobStatus.CANCELLED: "停止済み",
    RemoteJobStatus.FINISHED: "終了",
    RemoteJobStatus.FAILED: "失敗",
    RemoteJobStatus.DOWNLOADING: "ダウンロード中",
    RemoteJobStatus.IMPORTED: "読込済み",
}


def default_remote_job_store_path() -> Path:
    """Return the per-user JSONL store path for remote dashboard jobs."""

    # Keep this independent from Qt so tests and command-line scripts can use it.
    if Path.home().exists():
        base = Path.home() / ".local" / "state" / "Molevia"
    else:  # pragma: no cover - defensive fallback
        base = Path.cwd() / ".molevia_state"
    return base / "remote_jobs.jsonl"


def status_label(status: RemoteJobStatus | str) -> str:
    if not isinstance(status, RemoteJobStatus):
        try:
            status = RemoteJobStatus(str(status))
        except Exception:
            return str(status)
    return _STATUS_LABELS.get(status, status.value)


def _parse_time(text: str) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def elapsed_text(state: RemoteJobState, *, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    start = _parse_time(state.submitted_at) or _parse_time(state.created_at)
    end = (_parse_time(state.updated_at) if state.is_terminal else None) or now
    if start is None:
        return ""
    seconds = max(0, int((end - start).total_seconds()))
    hours, rem = divmod(seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return f"{hours:d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def row_from_state(state: RemoteJobState, *, now: datetime | None = None) -> JobDashboardRow:
    return JobDashboardRow(
        job_uuid=state.job_uuid,
        job_name=state.job_name,
        program=state.program_id,
        profile=state.profile_name,
        scheduler=state.scheduler,
        status=status_label(state.status),
        remote_job_id=state.remote_job_id,
        remote_dir=state.remote_job_dir,
        submitted_at=state.submitted_at,
        elapsed=elapsed_text(state, now=now),
        last_message=state.last_message,
        archived=state.archived,
    )


class JobDashboardModel:
    """Persistence-aware collection of RemoteJobState objects."""

    def __init__(self, store: RemoteJobStore | None = None, jobs: Iterable[RemoteJobState] = ()) -> None:
        self.store = store
        self.jobs: list[RemoteJobState] = list(jobs)

    @classmethod
    def from_store(cls, path: str | Path | None = None) -> "JobDashboardModel":
        store = RemoteJobStore(path or default_remote_job_store_path())
        return cls(store=store, jobs=store.load())

    def load(self) -> list[RemoteJobState]:
        if self.store is not None:
            self.jobs = self.store.load()
        return list(self.jobs)

    def save(self) -> None:
        if self.store is not None:
            self.store.save_all(self.jobs)

    def rows(
        self,
        *,
        program: str = "",
        profile: str = "",
        status: RemoteJobStatus | str | None = None,
        text: str = "",
        include_archived: bool = False,
    ) -> list[JobDashboardRow]:
        return [row_from_state(job) for job in self.filtered_jobs(program=program, profile=profile, status=status, text=text, include_archived=include_archived)]

    def filtered_jobs(
        self,
        *,
        program: str = "",
        profile: str = "",
        status: RemoteJobStatus | str | None = None,
        text: str = "",
        include_archived: bool = False,
    ) -> list[RemoteJobState]:
        wanted_status: RemoteJobStatus | None = None
        if status:
            wanted_status = status if isinstance(status, RemoteJobStatus) else RemoteJobStatus(str(status))
        program = program.strip().lower()
        profile = profile.strip()
        text = text.strip().lower()
        result: list[RemoteJobState] = []
        for job in self.jobs:
            if job.archived and not include_archived:
                continue
            if program and job.program_id != program:
                continue
            if profile and job.profile_name != profile:
                continue
            if wanted_status is not None and job.status != wanted_status:
                continue
            if text and text not in " ".join([job.job_name, job.remote_job_id, job.remote_job_dir, job.last_message]).lower():
                continue
            result.append(job)
        return result

    def upsert(self, state: RemoteJobState) -> RemoteJobState:
        self.jobs = [job for job in self.jobs if job.job_uuid != state.job_uuid]
        self.jobs.append(state)
        self.save()
        return state

    def get(self, job_uuid: str) -> RemoteJobState | None:
        for job in self.jobs:
            if job.job_uuid == job_uuid:
                return job
        return None

    def duplicate(self, job_uuid: str) -> RemoteJobState | None:
        original = self.get(job_uuid)
        if original is None:
            return None
        clone = RemoteJobState(
            job_name=original.job_name + "_copy",
            program_id=original.program_id,
            profile_name=original.profile_name,
            scheduler=original.scheduler,
            remote_job_dir=original.remote_job_dir,
            local_stage_dir=original.local_stage_dir,
            source_job_uuid=original.job_uuid,
        )
        clone.transition(RemoteJobStatus.CREATED, "duplicated from " + original.job_uuid)
        return self.upsert(clone)

    def resubmit_clone(self, job_uuid: str) -> RemoteJobState | None:
        """Create a clean CREATED clone intended for resubmission."""

        original = self.get(job_uuid)
        if original is None:
            return None
        clone = RemoteJobState(
            job_name=original.job_name,
            program_id=original.program_id,
            profile_name=original.profile_name,
            scheduler=original.scheduler,
            remote_job_dir=original.remote_job_dir,
            local_stage_dir=original.local_stage_dir,
            source_job_uuid=original.job_uuid,
        )
        clone.transition(RemoteJobStatus.CREATED, "created for resubmit from " + original.job_uuid)
        return self.upsert(clone)

    def archive(self, job_uuid: str, archived: bool = True) -> RemoteJobState | None:
        state = self.get(job_uuid)
        if state is None:
            return None
        state.mark_archived(archived)
        return self.upsert(state)

    def delete(self, job_uuid: str) -> bool:
        before = len(self.jobs)
        self.jobs = [job for job in self.jobs if job.job_uuid != job_uuid]
        changed = len(self.jobs) != before
        if changed:
            self.save()
        return changed

    def refresh_status(self, job_uuid: str, profile: RemoteProfile, transport: RemoteTransport) -> RemoteJobState | None:
        state = self.get(job_uuid)
        if state is None:
            return None
        refreshed = refresh_remote_job_status(profile, transport, state)
        return self.upsert(refreshed)

    def cancel(self, job_uuid: str, profile: RemoteProfile, transport: RemoteTransport) -> RemoteJobState | None:
        state = self.get(job_uuid)
        if state is None:
            return None
        cancelled = cancel_remote_job(profile, transport, state)
        return self.upsert(cancelled)

    def download(self, job_uuid: str, profile: RemoteProfile, transport: RemoteTransport, local_dir: str | Path) -> list[Path]:
        state = self.get(job_uuid)
        if state is None:
            return []
        state.transition(RemoteJobStatus.DOWNLOADING, "downloading remote results")
        self.upsert(state)
        files = download_remote_results(profile, transport, state, local_dir=local_dir)
        self.upsert(state)
        return files

    def tail_log(self, job_uuid: str, profile: RemoteProfile, transport: RemoteTransport, *, lines: int = 80) -> str:
        state = self.get(job_uuid)
        if state is None:
            return ""
        # Stage 14 dashboard may be opened after application restart, without
        # the original RemoteJobPackage object.  Reconstruct the primary log path
        # from state for scheduler tail commands.
        from molecule_editor.core.remote_jobs import RemoteJobPackage
        from molecule_editor.core.remote_paths import RemotePathSet

        log_name = f"{state.job_name}.log"
        remote_dir = state.remote_job_dir.rstrip("/")
        paths = RemotePathSet(
            remote_job_dir=remote_dir,
            input_file=remote_dir + "/input.gjf",
            submit_script=remote_dir + "/submit.sh",
            stdout_file=remote_dir + "/stdout.txt",
            stderr_file=remote_dir + "/stderr.txt",
            primary_log_file=remote_dir + "/" + log_name,
        )
        package = RemoteJobPackage(
            job_name=state.job_name,
            program_id=state.program_id,
            input_filename="input.gjf",
            input_text="",
            submit_script_text="",
            scheduler=state.scheduler,
            remote_paths=paths,
        )
        return tail_remote_log(profile, transport, package, lines=lines)
