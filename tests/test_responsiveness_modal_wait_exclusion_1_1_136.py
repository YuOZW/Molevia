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


def _summary_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_modal_window_blocked_interval_marks_parent_effective_latency(monkeypatch, tmp_path: Path) -> None:
    _app()
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import (
        ux_input_accepted,
        ux_input_first_feedback,
        ux_input_settled,
        ux_input_state_commit,
        ux_input_transaction,
        ux_responsiveness_trace_paths,
    )
    from molecule_editor.gui.error_reporter import (
        _active_qt_user_wait_count_for_tests,
        _begin_qt_user_wait_interval,
        _end_qt_user_wait_interval,
    )

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    widget = QtWidgets.QWidget()
    blocked = QtCore.QEvent(QtCore.QEvent.Type.WindowBlocked)
    unblocked = QtCore.QEvent(QtCore.QEvent.Type.WindowUnblocked)

    with ux_input_transaction("tool_button_click", input_name="open_settings"):
        ux_input_accepted()
        ux_input_first_feedback()
        _begin_qt_user_wait_interval(widget, blocked)
        assert _active_qt_user_wait_count_for_tests() == 1
        time.sleep(0.01)
        _end_qt_user_wait_interval(widget, unblocked)
        assert _active_qt_user_wait_count_for_tests() == 0
        ux_input_state_commit()
        ux_input_settled()

    paths = ux_responsiveness_trace_paths()
    rows = _summary_rows(Path(paths["responsiveness_summary_csv"]))
    by_type = {row["input_type"]: row for row in rows}
    assert {"tool_button_click", "modal_dialog_wait"} <= set(by_type)

    parent = by_type["tool_button_click"]
    assert parent["excluded_from_latency_ranking"] == "1"
    assert parent["exclusion_reason"] == "qt_window_blocked_modal"
    assert float(parent["excluded_user_wait_ms"]) > 0.0
    assert float(parent["effective_latency_ms"]) < float(parent["input_to_settled_ms"])

    wait = by_type["modal_dialog_wait"]
    assert wait["input_category"] == "user_wait"
    assert wait["excluded_from_latency_ranking"] == "1"
    assert float(wait["excluded_user_wait_ms"]) > 0.0

    events = _read_jsonl(Path(paths["responsiveness_events_jsonl"]))
    phases_by_type: dict[str, set[str]] = {}
    for event in events:
        phases_by_type.setdefault(event["input_type"], set()).add(event["phase"])
    assert {"user_wait_start", "user_wait_end"} <= phases_by_type["tool_button_click"]
    assert {"user_wait_start", "user_wait_end", "settled"} <= phases_by_type["modal_dialog_wait"]
    performance.reset_perf_trace_for_tests()


def test_qmenu_show_hide_is_retained_user_wait_interval(monkeypatch, tmp_path: Path) -> None:
    _app()
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import ux_responsiveness_trace_paths
    from molecule_editor.gui.error_reporter import (
        _active_qt_user_wait_count_for_tests,
        _begin_qt_user_wait_interval,
        _end_qt_user_wait_interval,
        _qt_input_transaction_type,
    )

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    menu = QtWidgets.QMenu()
    show_event = QtCore.QEvent(QtCore.QEvent.Type.Show)
    hide_event = QtCore.QEvent(QtCore.QEvent.Type.Hide)
    assert _qt_input_transaction_type(menu, show_event) == ""
    assert _qt_input_transaction_type(menu, hide_event) == ""

    _begin_qt_user_wait_interval(menu, show_event)
    assert _active_qt_user_wait_count_for_tests() == 1
    time.sleep(0.01)
    _end_qt_user_wait_interval(menu, hide_event)
    assert _active_qt_user_wait_count_for_tests() == 0

    paths = ux_responsiveness_trace_paths()
    rows = _summary_rows(Path(paths["responsiveness_summary_csv"]))
    assert len(rows) == 1
    row = rows[0]
    assert row["input_type"] == "context_menu_user_wait"
    assert row["input_category"] == "user_wait"
    assert row["input_subtype"] == "Show"
    assert row["excluded_from_latency_ranking"] == "1"
    assert row["exclusion_reason"] == "qt_menu_popup"
    assert float(row["excluded_user_wait_ms"]) > 0.0
    assert float(row["input_to_settled_ms"]) >= float(row["excluded_user_wait_ms"])
    performance.reset_perf_trace_for_tests()


def test_context_menu_event_still_wraps_blocking_exec_as_user_wait() -> None:
    _app()
    from molecule_editor.gui.error_reporter import _qt_input_category_for_transaction, _qt_input_transaction_type

    widget = QtWidgets.QWidget()
    context_event = make_context_menu_event()
    assert _qt_input_transaction_type(widget, context_event) == "context_menu_user_wait"
    assert _qt_input_category_for_transaction("context_menu_user_wait", widget, context_event) == "user_wait"


def test_analyzer_reports_user_wait_intervals_and_effective_latency(tmp_path: Path) -> None:
    from tools.analyze_ux_trace import load_responsiveness_events, render_responsiveness_report

    trace = tmp_path / "responsiveness_events.jsonl"
    rows = [
        {"schema_version": 2, "index": 1, "kind": "ux_input_phase", "phase": "input_received", "input_id": "tool", "input_type": "tool_button_click", "input_category": "discrete", "input_name": "open", "burst_id": "", "elapsed_ms": 0, "metadata": {"input_category": "discrete"}},
        {"schema_version": 2, "index": 2, "kind": "ux_input_phase", "phase": "first_feedback", "input_id": "tool", "input_type": "tool_button_click", "input_category": "discrete", "input_name": "open", "burst_id": "", "elapsed_ms": 1, "metadata": {"input_category": "discrete"}},
        {"schema_version": 2, "index": 3, "kind": "ux_input_phase", "phase": "user_wait_start", "input_id": "tool", "input_type": "tool_button_click", "input_category": "discrete", "input_name": "open", "burst_id": "", "elapsed_ms": 5, "metadata": {"input_category": "discrete", "excluded_from_latency_ranking": True, "exclusion_reason": "qt_window_blocked_modal"}},
        {"schema_version": 2, "index": 4, "kind": "ux_input_phase", "phase": "user_wait_end", "input_id": "tool", "input_type": "tool_button_click", "input_category": "discrete", "input_name": "open", "burst_id": "", "elapsed_ms": 2005, "metadata": {"input_category": "discrete", "excluded_from_latency_ranking": True, "exclusion_reason": "qt_window_blocked_modal"}},
        {"schema_version": 2, "index": 5, "kind": "ux_input_phase", "phase": "settled", "input_id": "tool", "input_type": "tool_button_click", "input_category": "discrete", "input_name": "open", "burst_id": "", "elapsed_ms": 2010, "metadata": {"input_category": "discrete", "excluded_from_latency_ranking": True, "exclusion_reason": "qt_window_blocked_modal"}},
    ]
    trace.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    report = render_responsiveness_report(load_responsiveness_events(tmp_path), top=10)
    assert "User wait intervals / excluded transactions" in report
    assert "raw duration ms" in report
    assert "effective latency ms" in report
    least = report.split("### Least responsive non-excluded individual inputs", 1)[1]
    assert "tool_button_click:open" not in least
