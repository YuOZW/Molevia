from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

PySide6 = pytest.importorskip("PySide6")
from PySide6 import QtWidgets


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


def _events(root: Path) -> list[dict]:
    matches = sorted(root.rglob("events.jsonl"))
    assert matches, f"events.jsonl not found below {root}"
    return [json.loads(line) for line in matches[0].read_text(encoding="utf-8").splitlines() if line.strip()]


def _dummy_tool_window():
    from molecule_editor.gui.calculation_browser.tool_area import CalculationBrowserToolAreaMixin

    class DummyToolWindow(CalculationBrowserToolAreaMixin, QtWidgets.QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.tool_area_widget = QtWidgets.QWidget(self)
            self.tool_area_layout = QtWidgets.QVBoxLayout(self.tool_area_widget)
            self.tree = QtWidgets.QTreeWidget()
            self.molecules = []
            self.view = SimpleNamespace()

        def _sync_structure_scope_widget(self) -> None:
            return None

    return DummyToolWindow()


def test_tool_view_profiling_records_build_section_widget_combo_and_signal_events(monkeypatch, tmp_path: Path) -> None:
    _app()
    from molecule_editor.core import performance
    from molecule_editor.workflow import WorkflowState

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    window = _dummy_tool_window()
    window._prepare_tool_area_page(WorkflowState.BUILDER)
    layout = window._tool_section("Profiling", "test.profiling", expanded=True)
    window._add_button_to_layout(layout, "Run", lambda: None)
    combo = window._make_visual_combo(["a", "b"], {"a": "A", "b": "B"}, "a", lambda _value: None, "profiling_combo")
    layout.addWidget(combo)

    rows = _events(tmp_path)
    names = [row["name"] for row in rows]
    assert "gui.tool_view.build.prepare_page" in names
    assert "gui.tool_view.build.page_activate" in names
    assert "gui.tool_view.build.section.test.profiling" in names
    assert "gui.tool_view.widget_created" in names
    assert "gui.tool_view.combo_rebuild" in names
    assert "gui.tool_view.signal_connect" in names

    combo_event = next(row for row in rows if row["name"] == "gui.tool_view.combo_rebuild")
    assert combo_event["metadata"]["object_name"] == "profiling_combo"
    assert combo_event["metadata"]["item_count"] == 2

    performance.reset_perf_trace_for_tests()


def test_tool_view_update_counters_are_emitted_per_flush(monkeypatch, tmp_path: Path) -> None:
    _app()
    from molecule_editor.core import performance
    from molecule_editor.gui.calculation_browser.tool_view_profile import begin_tool_view_update, end_tool_view_update

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    window = _dummy_tool_window()
    begin_tool_view_update(window, state="builder", kind="", signature="unit")
    layout = window._tool_section("Counter", "counter.section")
    window._add_button_to_layout(layout, "Run", lambda: None)
    end_tool_view_update(window, workflow_state="builder", tree_kind="", signature_hit=False)

    rows = _events(tmp_path)
    counter = next(row for row in rows if row["name"] == "gui.tool_view.update.counters")
    metadata = counter["metadata"]
    assert int(metadata["widget_created"]) >= 2
    assert int(metadata["section_created"]) == 1
    assert int(metadata["button_created"]) == 1
    assert int(metadata["signal_connect"]) >= 2

    performance.reset_perf_trace_for_tests()


def test_tool_view_trace_disabled_does_not_create_perf_trace(monkeypatch) -> None:
    _app()
    from molecule_editor.core import performance
    from molecule_editor.gui.calculation_browser.tool_view_profile import begin_tool_view_update, end_tool_view_update

    performance.reset_perf_trace_for_tests()
    monkeypatch.delenv("MOLEVIA_UX_TRACE", raising=False)
    monkeypatch.delenv("MOLEVIA_PERF_TRACE", raising=False)

    window = _dummy_tool_window()
    begin_tool_view_update(window, state="builder", kind="", signature="unit")
    layout = window._tool_section("No trace", "no.trace")
    window._add_button_to_layout(layout, "Run", lambda: None)
    end_tool_view_update(window, workflow_state="builder")

    assert performance.perf_trace_paths() == {}
    performance.reset_perf_trace_for_tests()


def test_analyzer_reports_tool_view_profiling_section(tmp_path: Path) -> None:
    from tools.analyze_perf_trace import load_trace_events
    from tools.analyze_ux_trace import render_ux_report

    events = tmp_path / "events.jsonl"
    rows = [
        {"schema_version": 1, "index": 1, "timestamp_iso": "2026-06-27T00:00:00+00:00", "kind": "span", "name": "gui.tool_view.build.total", "duration_ms": 12.5, "thread_id": "1", "thread_name": "MainThread", "metadata": {"workflow_state": "builder"}},
        {"schema_version": 1, "index": 2, "timestamp_iso": "2026-06-27T00:00:00.001000+00:00", "kind": "event", "name": "gui.tool_view.update.counters", "duration_ms": None, "thread_id": "1", "thread_name": "MainThread", "metadata": {"widget_created": 4, "section_created": 1, "button_created": 2, "combo_rebuild": 1, "combo_items": 3, "signal_connect": 5}},
        {"schema_version": 1, "index": 3, "timestamp_iso": "2026-06-27T00:00:00.002000+00:00", "kind": "event", "name": "gui.tool_view.combo_rebuild", "duration_ms": None, "thread_id": "1", "thread_name": "MainThread", "metadata": {"object_name": "visual_display_mode_combo", "amount": 1}},
    ]
    events.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

    report = render_ux_report(load_trace_events(tmp_path), top=10)
    assert "Tool view profiling" in report
    assert "gui.tool_view.build.total" in report
    assert "widget_created" in report
    assert "visual_display_mode_combo" in report
