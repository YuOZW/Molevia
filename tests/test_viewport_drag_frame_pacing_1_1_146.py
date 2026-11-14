from __future__ import annotations

import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from tests.qt_event_helpers import make_context_menu_event, make_mouse_event

from molecule_editor.gui.molecule_view_rendering import RenderRequestCoalescingMixin
from molecule_editor.gui.molecule_view_viewport_responsiveness import ViewportResponsivenessMixin
from molecule_editor.gui.molecule_view_lod import InteractionLodMixin
from molecule_editor.gui.view_center_throttle import ViewCenterThrottle

ROOT = Path(__file__).resolve().parents[1]


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


class _FakeViewport(QtCore.QObject, ViewportResponsivenessMixin, RenderRequestCoalescingMixin):
    def __init__(self) -> None:
        super().__init__()
        self.vtk_widget = QtWidgets.QWidget()
        self.vtk_widget.setObjectName("molecule_view_canvas")
        self._vtk_is_shutting_down = False
        self.render_sources: list[str] = []
        self._init_render_coalescing()
        self._init_viewport_responsiveness()

    def _render_impl(self) -> None:
        self.render_sources.append("render")


def _mouse_event(
    event_type: QtCore.QEvent.Type,
    *,
    button: QtCore.Qt.MouseButton,
    buttons: QtCore.Qt.MouseButton | QtCore.Qt.MouseButtons | None = None,
) -> QtGui.QMouseEvent:
    return make_mouse_event(
        event_type,
        local_pos=QtCore.QPointF(10, 10),
        button=button,
        buttons=buttons if buttons is not None else button,
    )


def _events(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_viewport_drag_frame_clock_emits_intermediate_and_final_frames(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import ux_input_context, ux_responsiveness_trace_paths

    _app()
    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))
    monkeypatch.setenv("MOLEVIA_VIEWPORT_DRAG_FRAME_CLOCK_MS", "16")

    viewport = _FakeViewport()
    press = _mouse_event(QtCore.QEvent.Type.MouseButtonPress, button=QtCore.Qt.MouseButton.RightButton)
    move = _mouse_event(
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
        viewport._viewport_before_qt_event(move)
        viewport._viewport_after_qt_event(move)

    viewport._viewport_drag_last_visual_commit_ms -= 100.0
    viewport._flush_viewport_drag_frame_clock()

    with ux_input_context(context):
        viewport._viewport_before_qt_event(release)
        viewport._viewport_after_qt_event(release)

    paths = ux_responsiveness_trace_paths()
    rows = _events(Path(paths["responsiveness_events_jsonl"]))
    phases = [row for row in rows if row["input_id"] == context.input_id]
    sources = [str(row.get("metadata", {}).get("surface") or row.get("metadata", {}).get("source") or "") for row in phases]

    assert context.metadata["frame_clock_enabled"] is True
    assert int(context.metadata["frame_clock_interval_ms"]) == 16
    assert "viewport_drag_frame_clock" in sources
    assert "viewport_drag_final_frame" in sources
    assert viewport.render_sources
    assert phases[-1]["phase"] == "settled"
    assert not viewport._viewport_drag_frame_clock.isActive()

    performance.reset_perf_trace_for_tests()


def test_view_center_updates_are_deferred_during_camera_drag() -> None:
    class _Timer:
        def __init__(self) -> None:
            self.started: list[int] = []
            self.stopped = False

        def stop(self) -> None:
            self.stopped = True

        def start(self, value: int) -> None:
            self.started.append(value)

    class _FakeView(InteractionLodMixin):
        def __init__(self) -> None:
            self._camera_interaction_active = True
            self._view_center_throttle = ViewCenterThrottle(interval_ms=100.0)
            self._view_center_flush_timer = _Timer()
            self.emitted: list[tuple[float, float, float]] = []

        def current_view_center(self):
            return (1.0, 2.0, 3.0)

        def _emit_view_center_changed(self, center, *, source: str, suppressed_count: int = 0) -> None:
            self.emitted.append(center)

    view = _FakeView()
    view._on_camera_changed()

    assert view.emitted == []
    assert view._view_center_throttle.pending_center == (1.0, 2.0, 3.0)
    assert view._view_center_flush_timer.stopped is True

    view._finish_camera_interaction()
    assert view.emitted == [(1.0, 2.0, 3.0)]


def test_viewport_drag_context_menu_suppression_and_frame_clock_are_wired() -> None:
    view_source = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")
    mixin_source = (ROOT / "molecule_editor" / "gui" / "molecule_view_viewport_responsiveness.py").read_text(encoding="utf-8")
    lod_source = (ROOT / "molecule_editor" / "gui" / "molecule_view_lod.py").read_text(encoding="utf-8")

    assert "NoContextMenu" in view_source
    assert "QContextMenuEvent" in view_source
    assert "return True" in view_source
    assert "viewport_drag_frame_clock" in mixin_source
    assert "viewport_drag_final_frame" in mixin_source
    assert "MOLEVIA_VIEWPORT_DRAG_FRAME_CLOCK_MS" in mixin_source
    assert "view_center_emit_deferred_during_drag" in lod_source
