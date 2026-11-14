from __future__ import annotations

"""Small state model for external computational-chemistry jobs."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Iterable, Optional


class CalculationJobStatus(str, Enum):
    """Stable status ids used by GUI and tests."""

    IDLE = "idle"
    INPUT_SAVED = "input_saved"
    INPUT_SAVE_FAILED = "input_save_failed"
    EXECUTABLE_MISSING = "executable_missing"
    RUNNING = "running"
    STOPPING = "stopping"
    FINISHED = "finished"
    FAILED = "failed"
    ERROR = "error"
    RESULTS_REQUESTED = "results_requested"


_STATUS_LABELS_JA = {
    CalculationJobStatus.IDLE: "未実行",
    CalculationJobStatus.INPUT_SAVED: "入力保存済み",
    CalculationJobStatus.INPUT_SAVE_FAILED: "入力保存失敗",
    CalculationJobStatus.EXECUTABLE_MISSING: "実行ファイル未検出",
    CalculationJobStatus.RUNNING: "実行中",
    CalculationJobStatus.STOPPING: "停止要求中",
    CalculationJobStatus.FINISHED: "正常終了",
    CalculationJobStatus.FAILED: "異常終了",
    CalculationJobStatus.ERROR: "実行エラー",
    CalculationJobStatus.RESULTS_REQUESTED: "結果読み込み要求済み",
}


_TERMINAL_STATUSES = {
    CalculationJobStatus.FINISHED,
    CalculationJobStatus.FAILED,
    CalculationJobStatus.ERROR,
    CalculationJobStatus.INPUT_SAVE_FAILED,
    CalculationJobStatus.EXECUTABLE_MISSING,
}


@dataclass
class CalculationJobState:
    """Serializable state for one local calculation run.

    This model intentionally does not import Qt.  GUI code owns the QProcess,
    while this object records the user-visible and loggable state transitions.
    """

    status: CalculationJobStatus = CalculationJobStatus.IDLE
    program: str = ""
    work_dir: str = ""
    input_paths: list[str] = field(default_factory=list)
    log_path: str = ""
    executable: str = ""
    command: str = ""
    result_files: list[str] = field(default_factory=list)
    exit_code: Optional[int] = None
    exit_status: str = ""
    error_message: str = ""
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None

    @property
    def is_running(self) -> bool:
        return self.status in {CalculationJobStatus.RUNNING, CalculationJobStatus.STOPPING}

    @property
    def is_terminal(self) -> bool:
        return self.status in _TERMINAL_STATUSES

    def reset(self) -> None:
        self.status = CalculationJobStatus.IDLE
        self.program = ""
        self.work_dir = ""
        self.input_paths.clear()
        self.log_path = ""
        self.executable = ""
        self.command = ""
        self.result_files.clear()
        self.exit_code = None
        self.exit_status = ""
        self.error_message = ""
        self.started_at = None
        self.finished_at = None

    def mark_input_saved(self, *, program: str, work_dir: str | Path, input_paths: Iterable[str | Path]) -> None:
        self.status = CalculationJobStatus.INPUT_SAVED
        self.program = program
        self.work_dir = str(work_dir)
        self.input_paths = [str(p) for p in input_paths]
        self.error_message = ""
        self.exit_code = None
        self.exit_status = ""
        self.finished_at = None

    def mark_input_save_failed(self, message: str) -> None:
        self.status = CalculationJobStatus.INPUT_SAVE_FAILED
        self.error_message = message
        self.finished_at = datetime.now(timezone.utc)

    def mark_executable_missing(self, *, program: str, message: str) -> None:
        self.status = CalculationJobStatus.EXECUTABLE_MISSING
        self.program = program
        self.error_message = message
        self.finished_at = datetime.now(timezone.utc)

    def start(
        self,
        *,
        program: str,
        work_dir: str | Path,
        executable: str,
        command: str,
        log_path: str | Path,
        input_paths: Iterable[str | Path] = (),
    ) -> None:
        self.status = CalculationJobStatus.RUNNING
        self.program = program
        self.work_dir = str(work_dir)
        self.executable = str(executable)
        self.command = command
        self.log_path = str(log_path)
        if input_paths:
            self.input_paths = [str(p) for p in input_paths]
        self.result_files.clear()
        self.exit_code = None
        self.exit_status = ""
        self.error_message = ""
        self.started_at = datetime.now(timezone.utc)
        self.finished_at = None

    def request_stop(self) -> None:
        if self.status == CalculationJobStatus.RUNNING:
            self.status = CalculationJobStatus.STOPPING

    def finish(self, *, exit_code: int, exit_status: str, result_files: Iterable[str | Path] = ()) -> None:
        self.exit_code = int(exit_code)
        self.exit_status = str(exit_status)
        self.result_files = [str(p) for p in result_files]
        self.status = CalculationJobStatus.FINISHED if exit_code == 0 else CalculationJobStatus.FAILED
        self.finished_at = datetime.now(timezone.utc)

    def error(self, message: str) -> None:
        self.status = CalculationJobStatus.ERROR
        self.error_message = message
        self.finished_at = datetime.now(timezone.utc)

    def mark_results_requested(self, result_files: Iterable[str | Path]) -> None:
        self.result_files = [str(p) for p in result_files]
        self.status = CalculationJobStatus.RESULTS_REQUESTED

    def label(self) -> str:
        base = _STATUS_LABELS_JA.get(self.status, self.status.value)
        if self.program:
            return f"{self.program}: {base}"
        return base

    def summary(self) -> str:
        pieces = [self.label()]
        if self.exit_code is not None:
            pieces.append(f"exit code {self.exit_code}")
        if self.error_message:
            pieces.append(self.error_message)
        return "（".join([pieces[0], " / ".join(pieces[1:]) + "）"]) if len(pieces) > 1 else pieces[0]
