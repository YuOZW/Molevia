from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtWidgets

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
        self.render_calls: list[str] = []
        self._init_render_coalescing()

    def _render_impl(self) -> None:
        self.render_calls.append("render")


def _pump_events() -> None:
    app = _app()
    for _ in range(5):
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents)


def test_same_event_loop_render_requests_are_coalesced_to_one_render() -> None:
    _app()
    view = _FakeRenderView()

    for _ in range(5):
        view._render(source="unit_test")

    assert view.render_calls == []
    assert view._render_pending is True
    assert view._render_pending_count == 5

    _pump_events()

    assert view.render_calls == ["render"]
    assert view._render_pending is False
    assert view._render_pending_count == 0


def test_immediate_render_flushes_pending_request_without_double_render() -> None:
    _app()
    view = _FakeRenderView()

    view._render(source="deferred")
    view._render(immediate=True, source="export_flush")
    _pump_events()

    assert view.render_calls == ["render"]
    assert view._render_pending is False
    assert view._render_pending_count == 0


def test_render_coalescing_is_mixin_and_dirty_refresh_request_path() -> None:
    view_source = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")
    dirty_source = (ROOT / "molecule_editor" / "gui" / "molecule_view_dirty_refresh.py").read_text(encoding="utf-8")
    render_source = (ROOT / "molecule_editor" / "gui" / "molecule_view_rendering.py").read_text(encoding="utf-8")

    assert "RenderRequestCoalescingMixin" in view_source
    assert "self._init_render_coalescing()" in view_source
    assert "def request_render" in dirty_source
    assert 'self._render(source="request_render")' in dirty_source
    assert "QTimer" in render_source
    assert "_flush_pending_render" in render_source
    assert "_render_pending_count" in render_source


def test_direct_render_window_render_calls_are_not_reintroduced_on_common_paths() -> None:
    gui_root = ROOT / "molecule_editor" / "gui"
    offenders: list[str] = []
    allowed = {
        "molecule_view_labels_export.py",  # export/capture path needs synchronous VTK large-image rendering.
        "crystal_figure_png.py",  # captures an independent offscreen render window synchronously.
        "interactor_style.py",  # VTK wheel interaction renders through the interactor itself.
    }
    for path in gui_root.rglob("*.py"):
        if path.name in allowed:
            continue
        text = path.read_text(encoding="utf-8")
        if ".Render()" in text or "render_window.Render" in text:
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
