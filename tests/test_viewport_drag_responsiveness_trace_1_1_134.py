from __future__ import annotations

import csv
import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from tests.qt_event_helpers import make_context_menu_event, make_mouse_event

from molecule_editor.gui.molecule_view_rendering import RenderRequestCoalescingMixin
from molecule_editor.gui.molecule_view_viewport_responsiveness import ViewportResponsivenessMixin

ROOT = Path(__file__).resolve().parents[1]


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


class _FakeViewport(QtCore.QObject, ViewportResponsivenessMixin):
    def __init__(self) -> None:
        super().__init__()
        self.vtk_widget = QtWidgets.QWidget()
        self.vtk_widget.setObjectName("molecule_view_canvas")
        self._init_viewport_responsiveness()


def _mouse_event(event_type: QtCore.QEvent.Type, *, button: QtCore.Qt.MouseButton, buttons: QtCore.Qt.MouseButton | QtCore.Qt.MouseButtons | None = None) -> QtGui.QMouseEvent:
    return make_mouse_event(
        event_type,
        local_pos=QtCore.QPointF(10, 10),
        button=button,
        buttons=buttons if buttons is not None else button,
    )


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_viewport_drag_is_one_retained_input_transaction(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import ux_input_context, ux_responsiveness_trace_paths

    _app()
    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    viewport = _FakeViewport()
    press = _mouse_event(QtCore.QEvent.Type.MouseButtonPress, button=QtCore.Qt.MouseButton.RightButton)
    move1 = _mouse_event(
        QtCore.QEvent.Type.MouseMove,
        button=QtCore.Qt.MouseButton.NoButton,
        buttons=QtCore.Qt.MouseButton.RightButton,
    )
    move2 = _mouse_event(
        QtCore.QEvent.Type.MouseMove,
        button=QtCore.Qt.MouseButton.NoButton,
        buttons=QtCore.Qt.MouseButton.RightButton,
    )
    release = _mouse_event(QtCore.QEvent.Type.MouseButtonRelease, button=QtCore.Qt.MouseButton.RightButton)

    context = viewport._viewport_responsiveness_context_for_qt_event(press)
    assert context is not None
    with ux_input_context(context):
        viewport._viewport_before_qt_event(press)
        viewport._viewport_after_qt_event(press)

    assert viewport._viewport_responsiveness_context_for_qt_event(move1) is context
    with ux_input_context(context):
        viewport._viewport_before_qt_event(move1)
        viewport._viewport_after_qt_event(move1)
        viewport._viewport_before_qt_event(move2)
        viewport._viewport_after_qt_event(move2)

    assert viewport._viewport_responsiveness_context_for_qt_event(release) is context
    with ux_input_context(context):
        viewport._viewport_before_qt_event(release)
        viewport._viewport_after_qt_event(release)

    paths = ux_responsiveness_trace_paths()
    events = _read_jsonl(Path(paths["responsiveness_events_jsonl"]))
    phases = [row["phase"] for row in events if row["input_id"] == context.input_id]
    assert phases.count("input_received") == 1
    assert "first_feedback" in phases
    assert "state_commit" in phases
    assert "visual_commit_requested" in phases
    assert "visual_commit_done" in phases
    assert phases[-1] == "settled"

    with Path(paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    assert rows[0]["input_type"] == "viewport_drag"
    assert rows[0]["input_name"] == "right_drag"
    assert int(rows[0]["max_backlog_depth"]) <= 1
    assert int(rows[0]["coalesced_input_count"]) >= 1
    assert int(rows[0]["dropped_input_count"]) >= 1

    performance.reset_perf_trace_for_tests()


def test_qt_notify_delegates_qvtk_events_to_viewport_retained_context() -> None:
    from molecule_editor.gui.error_reporter import _qt_input_transaction_type

    class QVTKRenderWindowInteractor(QtWidgets.QWidget):
        pass

    widget = QVTKRenderWindowInteractor()
    move = _mouse_event(
        QtCore.QEvent.Type.MouseMove,
        button=QtCore.Qt.MouseButton.NoButton,
        buttons=QtCore.Qt.MouseButton.RightButton,
    )
    assert _qt_input_transaction_type(widget, move) == ""

    error_reporter = (ROOT / "molecule_editor" / "gui" / "error_reporter.py").read_text(encoding="utf-8")
    assert "_viewport_responsiveness_context_for_qt_event" in error_reporter
    assert "ux_input_context(context)" in error_reporter


def test_viewport_responsiveness_wiring_is_static_and_guarded() -> None:
    view_source = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")
    mixin_source = (ROOT / "molecule_editor" / "gui" / "molecule_view_viewport_responsiveness.py").read_text(encoding="utf-8")
    style_source = (ROOT / "molecule_editor" / "gui" / "interactor_style.py").read_text(encoding="utf-8")

    assert "ViewportResponsivenessMixin" in view_source
    assert "self._init_viewport_responsiveness()" in view_source
    assert "render_callback=lambda: self._render(source=\"wheel_zoom\")" in view_source
    assert "viewport_drag" in mixin_source
    assert "stale_viewport_drag_update_superseded" in mixin_source
    assert "settle_policy=\"manual_release\"" in mixin_source
    assert "render_callback" in style_source
    assert "self.render_callback()" in style_source
