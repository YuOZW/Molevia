from __future__ import annotations

import pytest

PySide6 = pytest.importorskip("PySide6")
from PySide6 import QtCore, QtWidgets

from molecule_editor.gui.calculation_browser.tool_area_deferred_details import (
    begin_deferred_detail_batch,
    deferred_tool_label,
    schedule_deferred_widget_detail,
)


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


def _flush_events(app: QtWidgets.QApplication, turns: int = 4) -> None:
    for _ in range(turns):
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents)


class _Owner:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.events: list[tuple[str, dict]] = []

    def _tool_view_count(self, metric: str, amount: int = 1, **_metadata) -> None:  # noqa: ANN001
        self.counts[metric] = self.counts.get(metric, 0) + int(amount)

    def _tool_view_event(self, name: str, **metadata) -> None:  # noqa: ANN001
        self.events.append((name, dict(metadata)))


def test_deferred_widget_detail_populates_tooltip_on_idle_turn() -> None:
    app = _app()
    owner = _Owner()
    begin_deferred_detail_batch(owner, workflow_state="result_viewer", tree_kind="gaussian_step")
    button = QtWidgets.QPushButton("Run")

    schedule_deferred_widget_detail(owner, button, target="tooltip", value=lambda: "heavy tooltip", detail_key="unit.tooltip")

    assert button.toolTip() == ""
    _flush_events(app)

    assert button.toolTip() == "heavy tooltip"
    assert owner.counts.get("deferred_detail_scheduled") == 1
    assert owner.counts.get("deferred_detail_applied") == 1


def test_deferred_label_uses_placeholder_then_idle_detail_text() -> None:
    app = _app()
    owner = _Owner()
    begin_deferred_detail_batch(owner)

    label = deferred_tool_label(owner, lambda: "full detail text", placeholder="loading", detail_key="unit.label")
    assert label.text() == "loading"

    _flush_events(app)

    assert label.text() == "full detail text"
    assert owner.counts.get("deferred_detail_applied") == 1


def test_deferred_detail_from_old_generation_is_cancelled() -> None:
    app = _app()
    owner = _Owner()
    begin_deferred_detail_batch(owner)
    label = QtWidgets.QLabel("initial")
    schedule_deferred_widget_detail(owner, label, target="text", value="old text", detail_key="old")

    begin_deferred_detail_batch(owner)
    _flush_events(app)

    assert label.text() == "initial"
    assert owner.counts.get("deferred_detail_cancelled") == 1
