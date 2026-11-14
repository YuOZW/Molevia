from __future__ import annotations

"""Asynchronous remote-job worker helpers.

The dataclasses are GUI-neutral enough to test without Qt.  The QObject worker is
kept thin and delegates all real work to the core remote workflow functions.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PySide6 import QtCore

from molecule_editor.core.calculation_input import CalculationInput
from molecule_editor.core.remote_jobs import RemoteJobState
from molecule_editor.core.remote_profiles import RemoteProfile
from molecule_editor.core.remote_transport import RemoteTransport, SubprocessSshTransport
from molecule_editor.core.remote_workflows import (
    cancel_remote_job,
    download_remote_results,
    refresh_remote_job_status,
    run_mockable_remote_workflow,
    tail_remote_log,
)

RemoteOperation = Literal["submit", "refresh", "tail", "cancel", "download"]


@dataclass(frozen=True)
class RemoteWorkerRequest:
    operation: RemoteOperation
    profile: RemoteProfile
    calculation: CalculationInput | None = None
    state: RemoteJobState | None = None
    local_stage_dir: str = ""
    local_download_dir: str = ""
    tail_lines: int = 120


@dataclass(frozen=True)
class RemoteWorkerResult:
    operation: RemoteOperation
    ok: bool
    state: RemoteJobState | None = None
    message: str = ""
    log_text: str = ""
    downloaded_files: tuple[str, ...] = ()


class RemoteJobWorker(QtCore.QObject):
    finished = QtCore.Signal(object)

    def __init__(self, request: RemoteWorkerRequest, transport: RemoteTransport | None = None) -> None:
        super().__init__()
        self.request = request
        self.transport = transport or SubprocessSshTransport()

    @QtCore.Slot()
    def run(self) -> None:
        try:
            result = perform_remote_worker_request(self.request, self.transport)
        except Exception as exc:  # pragma: no cover - defensive GUI wrapper
            result = RemoteWorkerResult(self.request.operation, False, self.request.state, str(exc))
        self.finished.emit(result)


def perform_remote_worker_request(request: RemoteWorkerRequest, transport: RemoteTransport) -> RemoteWorkerResult:
    op = request.operation
    if op == "submit":
        if request.calculation is None:
            return RemoteWorkerResult(op, False, message="CalculationInput is required for submit.")
        package, state = run_mockable_remote_workflow(
            request.calculation,
            request.profile,
            transport,
            local_stage_dir=request.local_stage_dir or None,
        )
        return RemoteWorkerResult(op, state.status.value not in {"failed"}, state, f"submitted {package.job_name}")
    if request.state is None:
        return RemoteWorkerResult(op, False, message="RemoteJobState is required.")
    state = request.state
    if op == "refresh":
        updated = refresh_remote_job_status(request.profile, transport, state)
        return RemoteWorkerResult(op, updated.status.value != "failed", updated, updated.last_message)
    if op == "cancel":
        updated = cancel_remote_job(request.profile, transport, state)
        return RemoteWorkerResult(op, updated.status.value in {"cancelled", "failed"}, updated, updated.last_message)
    if op == "tail":
        from molecule_editor.core.remote_jobs import RemoteJobPackage
        from molecule_editor.core.remote_paths import RemotePathSet

        remote_dir = state.remote_job_dir.rstrip("/")
        paths = RemotePathSet(
            remote_job_dir=remote_dir,
            input_file=remote_dir + "/input.gjf",
            submit_script=remote_dir + "/submit.sh",
            stdout_file=remote_dir + "/stdout.txt",
            stderr_file=remote_dir + "/stderr.txt",
            primary_log_file=remote_dir + "/" + state.job_name + ".log",
        )
        package = RemoteJobPackage(state.job_name, state.program_id, "input.gjf", "", "", state.scheduler, paths)
        text = tail_remote_log(request.profile, transport, package, lines=request.tail_lines)
        return RemoteWorkerResult(op, True, state, "tail updated", text)
    if op == "download":
        if not request.local_download_dir:
            return RemoteWorkerResult(op, False, state, "Download directory is empty.")
        files = download_remote_results(request.profile, transport, state, local_dir=Path(request.local_download_dir))
        return RemoteWorkerResult(op, True, state, f"downloaded {len(files)} file(s)", downloaded_files=tuple(str(p) for p in files))
    return RemoteWorkerResult(op, False, state, f"Unsupported operation: {op}")


__all__ = ["RemoteJobWorker", "RemoteWorkerRequest", "RemoteWorkerResult", "perform_remote_worker_request"]
