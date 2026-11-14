from __future__ import annotations

import json
from pathlib import Path

import pytest

PySide6 = pytest.importorskip("PySide6")
from PySide6 import QtCore, QtWidgets


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


def _drain_events() -> None:
    app = _app()
    for _ in range(5):
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 50)


def _item(label: str) -> QtWidgets.QTreeWidgetItem:
    return QtWidgets.QTreeWidgetItem([label])


class _DummyToolWindow(QtWidgets.QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.tree = QtWidgets.QTreeWidget(self)
        self.updated_items: list[QtWidgets.QTreeWidgetItem | None] = []

    def _update_tool_area(self, item=None):  # noqa: ANN001, ANN201
        self.updated_items.append(item)


def _events(root: Path) -> list[dict]:
    matches = sorted(root.rglob("events.jsonl"))
    assert matches, f"events.jsonl not found below {root}"
    return [json.loads(line) for line in matches[0].read_text(encoding="utf-8").splitlines() if line.strip()]


def test_request_tool_area_update_coalesces_to_latest_item() -> None:
    _app()
    from molecule_editor.gui.calculation_browser.tool_area_update_coalescing import request_tool_area_update

    window = _DummyToolWindow()
    first = _item("first")
    second = _item("second")
    third = _item("third")

    request_tool_area_update(window, first, reason="first")
    request_tool_area_update(window, second, reason="second")
    request_tool_area_update(window, third, reason="third")
    assert window.updated_items == []

    _drain_events()

    assert window.updated_items == [third]


def test_direct_update_tool_area_remains_immediate() -> None:
    _app()
    window = _DummyToolWindow()
    item = _item("immediate")

    window._update_tool_area(item)

    assert window.updated_items == [item]


def test_tool_view_coalescing_trace_and_analyzer(monkeypatch, tmp_path: Path) -> None:
    _app()
    from molecule_editor.core import performance
    from molecule_editor.gui.calculation_browser.tool_area_update_coalescing import request_tool_area_update
    from tools.analyze_perf_trace import load_trace_events
    from tools.analyze_ux_trace import render_ux_report

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    window = _DummyToolWindow()
    request_tool_area_update(window, _item("a"), reason="tree")
    request_tool_area_update(window, _item("b"), reason="tree")
    _drain_events()

    names = [row["name"] for row in _events(tmp_path)]
    assert "gui.tool_view.update.request_queued" in names
    assert "gui.tool_view.update.coalesced" in names
    assert "gui.tool_view.update.flush_requested" in names

    report = render_ux_report(load_trace_events(tmp_path), top=10)
    assert "Tool view profiling" in report
    assert "update_coalesced" in report

    performance.reset_perf_trace_for_tests()
