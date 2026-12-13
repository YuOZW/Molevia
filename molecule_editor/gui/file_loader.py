from __future__ import annotations

import logging
from collections import deque
from pathlib import Path
from typing import Iterable, Optional

from PySide6 import QtCore

from molecule_editor.core.document_io import DocumentLoadResult, load_structure_documents
from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.preferences import CrystalDisplayPreferences, FileLoadingPreferences
from molecule_editor.core.preferences_runtime import document_load_options_from_preferences
from molecule_editor.core.parser_progress import ParserCancellationToken
from molecule_editor.core.startup_trace import startup_duration, startup_span, startup_timer
from molecule_editor.core.ux_responsiveness import (
    ux_input_accepted,
    ux_input_blocked,
    ux_input_first_feedback,
    ux_input_phase,
    ux_input_state_commit,
    ux_input_transaction,
)

_LOG = logging.getLogger(__name__)


class StructureFileLoadWorker(QtCore.QObject):
    """Worker object that reads structure files outside the GUI thread."""

    resultReady = QtCore.Signal(object)  # DocumentLoadResult
    progressChanged = QtCore.Signal(int, int, str)  # completed, total, current path
    parserProgressChanged = QtCore.Signal(int, int, str, str)  # current, total, path, phase
    finished = QtCore.Signal()

    def __init__(
        self,
        *,
        paths: Iterable[str] = (),
        cancel_token: ParserCancellationToken | None = None,
        auto_bond_order_inference: str = "conservative",
        load_preferences: FileLoadingPreferences | None = None,
        crystal_display_preferences: CrystalDisplayPreferences | None = None,
    ) -> None:
        super().__init__()
        self._paths = list(paths)
        self._cancel_token = cancel_token or ParserCancellationToken()
        self.auto_bond_order_inference = str(auto_bond_order_inference or "conservative")
        self.load_preferences = load_preferences or FileLoadingPreferences()
        self.crystal_display_preferences = crystal_display_preferences or CrystalDisplayPreferences()

    @QtCore.Slot()
    def cancel(self) -> None:
        self._cancel_token.cancel()

    @QtCore.Slot()
    def run(self) -> None:
        self.load(self._paths)

    @QtCore.Slot(list)
    def load(self, paths: list[str]) -> None:
        _startup_total = startup_timer()
        try:
            total = len(paths)
            for index, raw_path in enumerate(paths, start=1):
                if self._cancel_token.is_cancelled():
                    break
                path = str(raw_path)

                def _progress_callback(*, phase: str, current: int = 0, total: int = 0, path: str = path, parser: str = "", detail: str = "", metadata: dict | None = None) -> None:
                    self._cancel_token.throw_if_cancelled(phase=phase, path=path)
                    phase_text = str(phase or "progress")
                    parser_text = str(parser or "parser")
                    detail_text = str(detail or "")
                    self.parserProgressChanged.emit(int(current or 0), int(total or 0), str(path or ""), phase_text)
                    ux_input_phase(
                        "background_progress",
                        parser_phase=phase_text,
                        parser=parser_text,
                        detail=detail_text,
                        current=int(current or 0),
                        total=int(total or 0),
                        path=str(path or ""),
                        **dict(metadata or {}),
                    )

                options = document_load_options_from_preferences(
                    self.load_preferences,
                    crystal_display_preferences=self.crystal_display_preferences,
                    parser_progress_callback=_progress_callback,
                    parser_cancel_token=self._cancel_token,
                    auto_bond_order_inference=self.auto_bond_order_inference,
                )
                with ux_input_transaction("parser_worker", input_name=Path(path).name, input_category="background", path=path):
                    ux_input_accepted(surface="parser_worker_start")
                    ux_input_first_feedback(surface="parser_progress_started", path=path)
                    ux_input_phase("background_start", path=path, parser="document_io")
                    with startup_span("file_loader.worker_path", path=path, index=index, total=total):
                        result = load_structure_documents(path, options=options)
                    if self._cancel_token.is_cancelled() or getattr(result, "cancelled", False):
                        ux_input_blocked(reason="parser_cancelled", path=path)
                        break
                    ux_input_phase("background_done", path=path, parser="document_io", document_count=len(getattr(result, "documents", ()) or ()))
                    ux_input_state_commit(surface="parser_worker_result_ready", path=path)
                if result.error:
                    _LOG.warning("failed to load structure file %s: %s", path, result.error)
                self.resultReady.emit(result)
                self.progressChanged.emit(index, total, path)
        except Exception as exc:  # defensive guard; normal per-file errors are in DocumentLoadResult.
            _LOG.exception("asynchronous file loading failed")
            self.resultReady.emit(DocumentLoadResult(path="", error=str(exc)))
        finally:
            startup_duration("file_loader.worker_total", _startup_total, path_count=len(paths))
            self.finished.emit()


class StructureFileLoader(QtCore.QObject):
    """Small controller that owns a QThread and emits per-file load results."""

    started = QtCore.Signal()
    startedWithTotal = QtCore.Signal(int)
    resultReady = QtCore.Signal(object)  # DocumentLoadResult
    progressChanged = QtCore.Signal(int, int, str)  # completed, total, current path
    parserProgressChanged = QtCore.Signal(int, int, str, str)  # current, total, path, phase
    finished = QtCore.Signal()

    def __init__(self, parent: Optional[QtCore.QObject] = None, *, auto_bond_order_inference: str = "conservative", load_preferences: FileLoadingPreferences | None = None, crystal_display_preferences: CrystalDisplayPreferences | None = None) -> None:
        super().__init__(parent)
        self._thread: Optional[QtCore.QThread] = None
        self._worker: Optional[StructureFileLoadWorker] = None
        self._cancel_token: ParserCancellationToken | None = None
        self._closed = False
        self._pending_results: deque[DocumentLoadResult] = deque()
        self._delivering = False
        self._finish_pending = False
        self.auto_bond_order_inference = str(auto_bond_order_inference or "conservative")
        self.load_preferences = load_preferences or FileLoadingPreferences()
        self.crystal_display_preferences = crystal_display_preferences or CrystalDisplayPreferences()

    def is_running(self) -> bool:
        # Keep ownership until queued results and finished have been delivered.
        return self._thread is not None

    def start(self, paths: Iterable[str | Path]) -> bool:
        _startup_started = startup_timer()
        normalized = [str(Path(p)) for p in paths]
        if not normalized or self._closed or self.is_running():
            return False

        thread = QtCore.QThread(self)
        self._cancel_token = ParserCancellationToken()
        worker = StructureFileLoadWorker(
            paths=normalized,
            cancel_token=self._cancel_token,
            auto_bond_order_inference=self.auto_bond_order_inference,
            load_preferences=self.load_preferences,
            crystal_display_preferences=self.crystal_display_preferences,
        )
        worker.moveToThread(thread)
        # A lambda connected to QThread.started runs in the creating thread
        # on PySide. A bound QObject slot respects the worker's affinity.
        thread.started.connect(worker.run, QtCore.Qt.ConnectionType.QueuedConnection)
        worker.resultReady.connect(self._deliver_result)
        worker.progressChanged.connect(self.progressChanged)
        worker.parserProgressChanged.connect(self.parserProgressChanged)
        # quit() is thread-safe and must work while the GUI is in shutdown().
        worker.finished.connect(thread.quit, QtCore.Qt.ConnectionType.DirectConnection)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._on_thread_finished)

        self._thread = thread
        self._worker = worker
        self.startedWithTotal.emit(len(normalized))
        self.started.emit()
        self.progressChanged.emit(0, len(normalized), "")
        thread.start()
        startup_duration("file_loader.controller_start", _startup_started, path_count=len(normalized))
        return True

    @QtCore.Slot()
    def cancel(self) -> None:
        # A queued slot cannot interrupt the worker's active parser call.
        if self._cancel_token is not None:
            self._cancel_token.cancel()

    def shutdown(self) -> None:
        self._closed = True
        self._pending_results.clear()
        self.cancel()
        if self._thread is not None:
            self._thread.wait()

    @QtCore.Slot(object)
    def _deliver_result(self, result: DocumentLoadResult) -> None:
        if self._closed:
            return
        self._pending_results.append(result)
        # A modal error dialog runs a nested event loop. Finish handling the
        # current file before delivering later results or ending the batch.
        if self._delivering:
            return
        self._delivering = True
        try:
            while self._pending_results:
                self.resultReady.emit(self._pending_results.popleft())
        finally:
            self._delivering = False
            if self._finish_pending:
                self._on_thread_finished()

    @QtCore.Slot()
    def _on_thread_finished(self) -> None:
        if self._delivering:
            self._finish_pending = True
            return
        self._finish_pending = False
        if self._thread is not None:
            self._thread.deleteLater()
        self._thread = None
        self._worker = None
        self._cancel_token = None
        if not self._closed:
            self.finished.emit()
