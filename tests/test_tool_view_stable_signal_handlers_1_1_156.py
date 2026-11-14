from __future__ import annotations

import pytest

PySide6 = pytest.importorskip("PySide6")
from PySide6 import QtWidgets

from molecule_editor.gui.calculation_browser.tool_area import CalculationBrowserToolAreaMixin
from molecule_editor.gui.calculation_browser.tool_area_signals import connect_tool_signal_once, set_tool_callback
from molecule_editor.workflow import WorkflowState


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


class DummyToolWindow(CalculationBrowserToolAreaMixin, QtWidgets.QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.counts: dict[str, int] = {}
        self.tool_area_widget = QtWidgets.QWidget(self)
        self.tool_area_layout = QtWidgets.QVBoxLayout(self.tool_area_widget)
        self._tool_workflow_state = WorkflowState.RESULT_VIEWER

    def _tool_view_count(self, metric: str, amount: int = 1, **_metadata) -> None:  # noqa: ANN001
        self.counts[metric] = self.counts.get(metric, 0) + int(amount)


def test_connect_tool_signal_once_skips_duplicate_connections() -> None:
    _app()
    owner = DummyToolWindow()
    button = QtWidgets.QPushButton("Run")
    calls = {"count": 0}

    def slot() -> None:
        calls["count"] += 1

    assert connect_tool_signal_once(owner, button, "clicked", button.clicked, slot, key="run.clicked") is True
    assert connect_tool_signal_once(owner, button, "clicked", button.clicked, slot, key="run.clicked") is False

    button.click()

    assert calls["count"] == 1
    assert owner.counts.get("signal_connect") == 1
    assert owner.counts.get("signal_connect_skipped") == 1


def test_workflow_tool_button_uses_stable_slot_and_mutable_callback_metadata() -> None:
    _app()
    owner = DummyToolWindow()
    calls: list[str] = []

    def first() -> None:
        calls.append("first")

    def second() -> None:
        calls.append("second")

    button = owner._button("Do it", first)
    # Reassign the action metadata as a persistent-page restore/sync path would.
    set_tool_callback(button, second, action_name="Do it", modal_launch_candidate=False)
    owner._connect_tool_signal_once(
        button,
        "clicked",
        button.clicked,
        owner._on_workflow_tool_button_clicked,
        key="workflow_tool_button.clicked",
        widget_type="QPushButton",
    )

    button.click()

    assert calls == ["second"]
    assert owner.counts.get("signal_connect") == 1
    assert owner.counts.get("signal_connect_skipped") == 1


def test_visual_combo_uses_stable_sender_based_handler() -> None:
    _app()
    owner = DummyToolWindow()
    seen: list[str] = []
    combo = owner._make_visual_combo(
        ["a", "b"],
        {"a": "A", "b": "B"},
        "a",
        lambda value: seen.append(str(value)),
        "test_visual_combo",
    )

    owner._connect_tool_signal_once(
        combo,
        "currentIndexChanged",
        combo.currentIndexChanged,
        owner._on_tool_combo_current_index_changed,
        key="tool_combo.currentIndexChanged",
        widget_type="QComboBox",
    )
    combo.setCurrentIndex(combo.findData("b"))

    assert seen == ["b"]
    assert owner.counts.get("signal_connect") == 1
    assert owner.counts.get("signal_connect_skipped") == 1
