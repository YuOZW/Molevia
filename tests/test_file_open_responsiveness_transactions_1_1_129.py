from __future__ import annotations

import csv
import json
from pathlib import Path

from PySide6 import QtGui, QtWidgets


ROOT = Path(__file__).resolve().parents[1]


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class _FakeLoader:
    def __init__(self, *, running: bool = False, start_ok: bool = True) -> None:
        self.running = running
        self.start_ok = start_ok
        self.started_paths: list[str] = []

    def is_running(self) -> bool:
        return self.running

    def start(self, paths: list[str]) -> bool:
        self.started_paths = list(paths)
        return self.start_ok

    def cancel(self) -> None:
        pass


class _FileOpenHarness(QtWidgets.QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        from molecule_editor.gui.main_window_file_actions import MainWindowFileActionsMixin

        self._mixin = MainWindowFileActionsMixin
        self.open_action = QtGui.QAction("Open", self)
        self.clear_open_files_action = QtGui.QAction("Clear", self)
        self._file_loader = _FakeLoader()
        self._file_loading_active = False
        self._file_loader_loaded_any = False
        self._file_loading_progress_bar = None
        self._file_loading_cancel_button = None
        self._file_loading_cancel_requested = False
        self._file_loading_total = 0
        self._file_loading_completed = 0

    # Bind only the methods exercised by these tests.  This keeps the harness
    # independent from the full VTK MainWindow while still testing the production
    # mixin code paths.
    from molecule_editor.gui.main_window_file_actions import (  # noqa: E402
        MainWindowFileActionsMixin as _Actions,
    )

    open_files = _Actions.open_files
    open_paths = _Actions.open_paths
    _open_paths_impl = _Actions._open_paths_impl
    _should_load_paths_async = _Actions._should_load_paths_async
    _show_file_open_loading_feedback = _Actions._show_file_open_loading_feedback
    _settle_input_before_native_file_dialog = _Actions._settle_input_before_native_file_dialog
    _on_file_loading_started = _Actions._on_file_loading_started
    _on_file_loading_progress = _Actions._on_file_loading_progress
    _on_file_loading_finished = _Actions._on_file_loading_finished
    _on_file_loading_finished_impl = _Actions._on_file_loading_finished_impl
    cancel_file_loading = _Actions.cancel_file_loading

    def _refresh_side_texts(self, *args: object, **kwargs: object) -> None:
        pass



def _prepare_trace(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core import ux_responsiveness

    performance.reset_perf_trace_for_tests()
    ux_responsiveness.reset_ux_responsiveness_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))


def test_file_open_load_shows_progress_before_background_loader_starts(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core.ux_responsiveness import ux_responsiveness_trace_paths

    _app()
    _prepare_trace(monkeypatch, tmp_path)
    path = tmp_path / "big.log"
    path.write_text("dummy", encoding="utf-8")

    window = _FileOpenHarness()
    window._file_loader = _FakeLoader()
    monkeypatch.setattr(window, "_should_load_paths_async", lambda paths, source="user": True)

    window.open_paths([str(path)], asynchronous=True, source="file_dialog_confirmed")

    assert window._file_loader.started_paths == [str(path)]
    assert window._file_loading_active is True
    assert window.open_action.isEnabled() is False
    progress = window._file_loading_progress_bar
    assert progress is not None and not progress.isHidden()
    assert progress.format() == "0/1"

    trace_paths = ux_responsiveness_trace_paths()
    events = _read_jsonl(Path(trace_paths["responsiveness_events_jsonl"]))
    file_events = [event for event in events if event["input_type"] == "file_open_load"]
    phases = [event["phase"] for event in file_events]
    assert phases[:2] == ["input_received", "input_accepted"]
    assert "first_feedback" in phases
    assert "state_commit" in phases
    feedback = next(event for event in file_events if event["phase"] == "first_feedback")
    assert feedback["metadata"]["surface"] == "file_loading_progress"

    with Path(trace_paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert any(row["input_type"] == "file_open_load" for row in rows)


def test_file_dialog_cancel_is_dropped_without_file_open_load(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core.ux_responsiveness import ux_responsiveness_trace_paths

    _app()
    _prepare_trace(monkeypatch, tmp_path)
    window = _FileOpenHarness()
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileNames", lambda *args, **kwargs: ([], ""))

    window.open_files()

    trace_paths = ux_responsiveness_trace_paths()
    events = _read_jsonl(Path(trace_paths["responsiveness_events_jsonl"]))
    input_types = {event["input_type"] for event in events}
    assert "file_dialog_open" in input_types
    assert "file_dialog_cancel" in input_types
    assert "file_open_load" not in input_types
    cancel_drop = [
        event
        for event in events
        if event["input_type"] == "file_dialog_cancel" and event["phase"] == "dropped"
    ]
    assert cancel_drop and cancel_drop[0]["metadata"]["reason"] == "file_dialog_cancel"


def test_native_file_dialog_is_settled_before_blocking_dialog_wait(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core.ux_responsiveness import ux_responsiveness_trace_paths

    _app()
    _prepare_trace(monkeypatch, tmp_path)
    window = _FileOpenHarness()

    def fake_dialog(*args: object, **kwargs: object) -> tuple[list[str], str]:
        trace_paths = ux_responsiveness_trace_paths()
        with Path(trace_paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        assert any(row["input_type"] == "file_dialog_open" for row in rows)
        return [], ""

    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileNames", fake_dialog)
    window.open_files()


def test_file_open_responsiveness_wiring_is_static() -> None:
    file_actions = (ROOT / "molecule_editor" / "gui" / "main_window_file_actions.py").read_text(encoding="utf-8")
    file_tree = (ROOT / "molecule_editor" / "gui" / "main_window_file_tree.py").read_text(encoding="utf-8")

    assert "file_dialog_open" in file_actions
    assert "native_file_dialog_about_to_open" in file_actions
    assert "file_dialog_cancel" in file_actions
    assert "file_open_load" in file_actions
    assert "legacy_input_type=\"file_open_paths\"" in file_actions
    assert "file_loading_progress" in file_actions
    assert "background_loader_start_requested" in file_actions
    assert "file_parse_complete" in file_actions
    assert "file_tree_root_added" in file_tree
    assert "first_structure_visible" in file_tree
