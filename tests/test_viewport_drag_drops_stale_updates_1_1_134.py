from __future__ import annotations

import csv
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.gui.molecule_view_rendering import RenderRequestCoalescingMixin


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


def test_viewport_drag_render_does_not_settle_until_release(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import (
        ux_input_accepted,
        ux_input_begin,
        ux_input_context,
        ux_input_first_feedback,
        ux_input_settled_if_no_pending,
        ux_input_state_commit,
        ux_responsiveness_trace_paths,
    )

    _app()
    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    view = _FakeRenderView()
    context = ux_input_begin("viewport_drag", input_name="right_drag", settle_policy="manual_release")
    with ux_input_context(context):
        ux_input_accepted(surface="viewport")
        ux_input_first_feedback(surface="viewport")
        ux_input_state_commit(surface="press")
        view._render(source="interactive_atom_quality")

    _pump_events()
    paths = ux_responsiveness_trace_paths()
    with Path(paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
        rows_before_release = list(csv.DictReader(fh))
    assert rows_before_release == []
    assert view.render_calls == 1

    context.metadata["release_seen"] = True
    with ux_input_context(context):
        ux_input_state_commit(surface="release")
        ux_input_settled_if_no_pending(context, surface="viewport_drag_release")

    with Path(paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
        rows_after_release = list(csv.DictReader(fh))
    assert len(rows_after_release) == 1
    assert rows_after_release[0]["input_type"] == "viewport_drag"
    assert rows_after_release[0]["input_to_visual_commit_ms"] != ""
    assert rows_after_release[0]["input_to_settled_ms"] != ""

    performance.reset_perf_trace_for_tests()


def test_direct_wheel_render_is_routed_through_view_render_callback() -> None:
    source = Path("molecule_editor/gui/interactor_style.py").read_text(encoding="utf-8")
    assert "render_callback" in source
    assert "self.render_callback()" in source
    assert "interactor.Render()" in source  # compatibility fallback remains for tests/standalone use.
