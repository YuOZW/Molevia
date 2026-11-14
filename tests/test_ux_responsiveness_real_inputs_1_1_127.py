from __future__ import annotations

import csv
import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from tests.qt_event_helpers import make_context_menu_event, make_mouse_event

from molecule_editor.gui.molecule_view_rendering import RenderRequestCoalescingMixin


ROOT = Path(__file__).resolve().parents[1]


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


class _FakeRenderView(QtCore.QObject, RenderRequestCoalescingMixin):
    def __init__(self) -> None:
        super().__init__()
        self._vtk_is_shutting_down = False
        self.render_calls = 0
        self._init_render_coalescing()

    def _render_impl(self) -> None:
        self.render_calls += 1


def _pump_events() -> None:
    app = _app()
    for _ in range(8):
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents)


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_deferred_render_flush_completes_originating_input_transaction(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import (
        ux_input_accepted,
        ux_input_first_feedback,
        ux_input_state_commit,
        ux_input_transaction,
        ux_responsiveness_trace_paths,
    )

    _app()
    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    view = _FakeRenderView()
    with ux_input_transaction("tree_navigation", input_name="KeyPress") as tx:
        ux_input_accepted(surface="qt_notify")
        ux_input_first_feedback(surface="tree_highlight")
        ux_input_state_commit(surface="tree_current_item")
        view._render(source="tree_navigation")

    # The transaction remains open after the Qt event because render has not
    # flushed yet; the timer callback must still be able to write visual/settled.
    _pump_events()

    paths = ux_responsiveness_trace_paths()
    rows = _read_jsonl(Path(paths["responsiveness_events_jsonl"]))
    phases = [row["phase"] for row in rows if row["input_id"] == tx.input_id]
    assert "visual_commit_requested" in phases
    assert "visual_commit_done" in phases
    assert phases[-1] == "settled"
    assert view.render_calls == 1

    with Path(paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
        summary_rows = list(csv.DictReader(fh))
    assert len(summary_rows) == 1
    assert summary_rows[0]["input_type"] == "tree_navigation"
    assert summary_rows[0]["input_to_visual_commit_ms"] != ""
    assert summary_rows[0]["input_to_settled_ms"] != ""

    performance.reset_perf_trace_for_tests()


def test_qt_notify_classifies_real_input_events_without_wrapping_native_file_dialog_wait() -> None:
    from molecule_editor.gui.error_reporter import _qt_input_transaction_type

    tree = QtWidgets.QTreeWidget()
    key = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_Down, QtCore.Qt.KeyboardModifier.NoModifier)
    assert _qt_input_transaction_type(tree, key) == "tree_navigation"

    checkbox = QtWidgets.QCheckBox()
    checkbox.setObjectName("crystal_overlay_pi_visible_box")
    release = make_mouse_event(
        QtCore.QEvent.Type.MouseButtonRelease,
        button=QtCore.Qt.MouseButton.LeftButton,
        buttons=QtCore.Qt.MouseButton.LeftButton,
    )
    # Since 1.1.138, checkbox state changes are measured from QCheckBox.toggled
    # instead of raw MouseButtonRelease events.
    assert _qt_input_transaction_type(checkbox, release) == ""

    # Empty-name QToolButton is commonly the toolbar Open button; its native
    # QFileDialog residence time must be excluded from responsiveness latency.
    tool_button = QtWidgets.QToolButton()
    assert _qt_input_transaction_type(tool_button, release) == ""


def test_real_input_wiring_is_present_on_main_paths() -> None:
    error_reporter = (ROOT / "molecule_editor" / "gui" / "error_reporter.py").read_text(encoding="utf-8")
    file_actions = (ROOT / "molecule_editor" / "gui" / "main_window_file_actions.py").read_text(encoding="utf-8")
    rendering = (ROOT / "molecule_editor" / "gui" / "molecule_view_rendering.py").read_text(encoding="utf-8")
    molecule_view = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")

    assert "_qt_input_transaction_type" in error_reporter
    assert "tree_navigation" in error_reporter
    assert "crystal_overlay_toggle" in error_reporter
    assert "QToolButton" in error_reporter and "native file-dialog user wait" in error_reporter
    assert "source=\"file_dialog_confirmed\"" in file_actions
    assert "ux_input_transaction(\n                \"file_open_load\"" in file_actions
    assert "legacy_input_type=\"file_open_paths\"" in file_actions
    assert "ux_input_transaction(\"file_open_async_result\"" in file_actions
    assert "current_ux_input_metadata()" in rendering
    assert "ux_input_context_from_metadata" in rendering
    assert "ux_input_settled(surface=\"viewport_render\"" in rendering
    assert "setObjectName(\"molecule_view_canvas\")" in molecule_view
