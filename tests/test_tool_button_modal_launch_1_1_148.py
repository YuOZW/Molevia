from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import pytest

PySide6 = pytest.importorskip("PySide6")
from PySide6 import QtCore, QtGui, QtWidgets

from tests.qt_event_helpers import make_context_menu_event, make_mouse_event


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


def _mouse_release() -> QtGui.QMouseEvent:
    return make_mouse_event(
        QtCore.QEvent.Type.MouseButtonRelease,
        button=QtCore.Qt.MouseButton.LeftButton,
        buttons=QtCore.Qt.MouseButton.LeftButton,
    )


def _summary_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_modal_launching_button_uses_dialog_show_as_first_feedback(monkeypatch, tmp_path: Path) -> None:
    _app()
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import (
        ux_input_accepted,
        ux_input_settled,
        ux_input_state_commit,
        ux_input_transaction,
        ux_responsiveness_trace_paths,
    )
    from molecule_editor.gui.error_reporter import _begin_qt_user_wait_interval, _end_qt_user_wait_interval

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    widget = QtWidgets.QDialog()
    blocked = QtCore.QEvent(QtCore.QEvent.Type.WindowBlocked)
    unblocked = QtCore.QEvent(QtCore.QEvent.Type.WindowUnblocked)

    with ux_input_transaction(
        "tool_button_click",
        input_name="計算をセットアップ...",
        input_category="discrete",
        action_name="計算をセットアップ...",
        modal_launch_candidate=True,
    ):
        ux_input_accepted(surface="qt_notify")
        # Simulate pre-dialog construction work.  There should be no early
        # first_feedback before the modal actually appears.
        time.sleep(0.005)
        _begin_qt_user_wait_interval(widget, blocked)
        time.sleep(0.005)
        _end_qt_user_wait_interval(widget, unblocked)
        ux_input_state_commit(surface="qt_event_handler")
        ux_input_settled(surface="qt_event_handler")

    paths = ux_responsiveness_trace_paths()
    events = _read_jsonl(Path(paths["responsiveness_events_jsonl"]))
    parent_events = [event for event in events if event["input_type"] == "tool_button_click"]
    first_feedback = next(event for event in parent_events if event["phase"] == "first_feedback")
    assert first_feedback["metadata"]["surface"] == "qt_user_wait_start"
    assert first_feedback["elapsed_ms"] >= 4.0

    rows = _summary_rows(Path(paths["responsiveness_summary_csv"]))
    parent = next(row for row in rows if row["input_type"] == "tool_button_click")
    assert parent["excluded_from_latency_ranking"] == "1"
    assert parent["exclusion_reason"] == "qt_window_blocked_modal"
    assert float(parent["excluded_user_wait_ms"]) > 0.0
    metadata = json.loads(parent["metadata_json"])
    assert metadata["action_name"] == "計算をセットアップ..."
    assert metadata["modal_launch_candidate"] is True
    performance.reset_perf_trace_for_tests()


def test_tool_button_trace_metadata_has_action_name_and_retired_guard() -> None:
    _app()
    from molecule_editor.gui.error_reporter import (
        _qt_button_feedback_should_wait_for_modal,
        _qt_input_transaction_type,
        _qt_tool_button_trace_metadata,
    )

    container = QtWidgets.QWidget()
    container.setObjectName("workflow_tools_container")
    button = QtWidgets.QPushButton("MO energy diagram...", container)
    button.setObjectName("workflow_tool_button_mo_energy_diagram")
    button.setAccessibleName("MO energy diagram")
    button.setProperty("molevia_workflow_tool_button", True)
    button.setProperty("molevia_action_name", "MO energy diagram...")
    event = _mouse_release()

    assert _qt_input_transaction_type(button, event) == "tool_button_click"
    metadata = _qt_tool_button_trace_metadata(button, event)
    assert metadata["action_name"] == "MO energy diagram..."
    assert metadata["action_text"] == "MO energy diagram..."
    assert metadata["workflow_tool_button"] is True
    assert metadata["modal_launch_candidate"] is True
    assert metadata["retired_workflow_receiver"] is False
    assert _qt_button_feedback_should_wait_for_modal(button, event, "tool_button_click") is True

    retired = QtWidgets.QWidget()
    retired.setObjectName("retired_workflow_tools_containerWindow")
    retired_button = QtWidgets.QPushButton("Old", retired)
    retired_meta = _qt_tool_button_trace_metadata(retired_button, event)
    assert retired_meta["retired_workflow_receiver"] is True


def test_workflow_tool_area_buttons_get_trace_identity_properties() -> None:
    app = _app()
    from molecule_editor.gui.calculation_browser.tool_area import CalculationBrowserToolAreaMixin
    from molecule_editor.workflow import WorkflowState

    class Dummy(CalculationBrowserToolAreaMixin):
        pass

    dummy = Dummy()
    dummy._tool_workflow_state = WorkflowState.RESULT_VIEWER
    calls: list[str] = []
    button = dummy._button("RMSD/差分レポート...", lambda: calls.append("called"))

    assert button.objectName().startswith("workflow_tool_button_")
    assert button.property("molevia_workflow_tool_button") is True
    assert button.property("molevia_action_name") == "RMSD/差分レポート..."
    assert button.property("molevia_modal_launch_candidate") is True
    assert button.property("workflow_state") == WorkflowState.RESULT_VIEWER.value

    button.click()
    assert calls == []
    app.processEvents()
    assert calls == ["called"]


def test_analyzer_reports_tool_workflow_button_launch_attribution(tmp_path: Path) -> None:
    from tools.analyze_ux_trace import load_responsiveness_events, render_responsiveness_report, tool_button_launch_summaries

    trace = tmp_path / "responsiveness_events.jsonl"
    rows = [
        {"schema_version": 3, "index": 1, "kind": "ux_input_phase", "phase": "input_received", "input_id": "btn", "input_type": "tool_button_click", "input_category": "discrete", "input_name": "MO energy diagram...", "burst_id": "", "elapsed_ms": 0, "metadata": {"input_category": "discrete", "action_name": "MO energy diagram...", "workflow_tool_button": True, "modal_launch_candidate": True}},
        {"schema_version": 3, "index": 2, "kind": "ux_input_phase", "phase": "first_feedback", "input_id": "btn", "input_type": "tool_button_click", "input_category": "discrete", "input_name": "MO energy diagram...", "burst_id": "", "elapsed_ms": 40, "metadata": {"input_category": "discrete", "action_name": "MO energy diagram...", "workflow_tool_button": True, "modal_launch_candidate": True}},
        {"schema_version": 3, "index": 3, "kind": "ux_input_phase", "phase": "user_wait_start", "input_id": "btn", "input_type": "tool_button_click", "input_category": "discrete", "input_name": "MO energy diagram...", "burst_id": "", "elapsed_ms": 42, "metadata": {"input_category": "discrete", "action_name": "MO energy diagram...", "workflow_tool_button": True, "modal_launch_candidate": True, "excluded_from_latency_ranking": True, "exclusion_reason": "qt_window_blocked_modal"}},
        {"schema_version": 3, "index": 4, "kind": "ux_input_phase", "phase": "user_wait_end", "input_id": "btn", "input_type": "tool_button_click", "input_category": "discrete", "input_name": "MO energy diagram...", "burst_id": "", "elapsed_ms": 1042, "metadata": {"input_category": "discrete", "action_name": "MO energy diagram...", "workflow_tool_button": True, "modal_launch_candidate": True, "excluded_from_latency_ranking": True, "exclusion_reason": "qt_window_blocked_modal"}},
        {"schema_version": 3, "index": 5, "kind": "ux_input_phase", "phase": "settled", "input_id": "btn", "input_type": "tool_button_click", "input_category": "discrete", "input_name": "MO energy diagram...", "burst_id": "", "elapsed_ms": 1050, "metadata": {"input_category": "discrete", "action_name": "MO energy diagram...", "workflow_tool_button": True, "modal_launch_candidate": True, "excluded_from_latency_ranking": True, "exclusion_reason": "qt_window_blocked_modal"}},
    ]
    trace.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    events = load_responsiveness_events(tmp_path)
    launch_rows = tool_button_launch_summaries(events)
    assert launch_rows[0]["action_name"] == "MO energy diagram..."
    assert launch_rows[0]["workflow_tool_button"] is True
    report = render_responsiveness_report(events, top=10)
    assert "Tool/workflow button launch attribution" in report
    assert "MO energy diagram" in report
