from __future__ import annotations

import csv
import json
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


def test_raw_mouse_events_do_not_duplicate_semantic_transactions() -> None:
    _app()
    from molecule_editor.gui.error_reporter import _qt_input_transaction_type, _semantic_signal_transaction_type

    tab = QtWidgets.QTabBar()
    combo = QtWidgets.QComboBox()
    check = QtWidgets.QCheckBox()
    event = _mouse_release()

    assert _qt_input_transaction_type(tab, event) == ""
    assert _qt_input_transaction_type(combo, event) == ""
    assert _qt_input_transaction_type(check, event) == ""

    assert _semantic_signal_transaction_type(tab, "currentChanged") == "tab_switch"
    assert _semantic_signal_transaction_type(combo, "currentIndexChanged") == "tool_combo_change"
    assert _semantic_signal_transaction_type(check, "toggled") == "tool_toggle_change"


def test_qcheckbox_toggled_signal_records_semantic_transaction(monkeypatch, tmp_path: Path) -> None:
    _app()
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import ux_responsiveness_trace_paths
    from molecule_editor.gui.error_reporter import _install_semantic_trace_hooks

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    check = QtWidgets.QCheckBox()
    check.setObjectName("crystal_overlay_morphology_visible_box")
    _install_semantic_trace_hooks(check)
    check.setChecked(True)

    paths = ux_responsiveness_trace_paths()
    rows = _summary_rows(Path(paths["responsiveness_summary_csv"]))
    assert len(rows) == 1
    row = rows[0]
    assert row["input_type"] == "crystal_overlay_toggle_change"
    assert row["input_category"] == "discrete"
    assert row["input_subtype"] == "toggled"
    assert row["input_to_state_commit_ms"] != ""
    assert row["excluded_from_latency_ranking"] == "0"
    metadata = json.loads(row["metadata_json"])
    assert metadata["checked"] is True
    assert metadata["receiver_name"] == "crystal_overlay_morphology_visible_box"
    performance.reset_perf_trace_for_tests()


def test_combo_index_changed_signal_records_semantic_transaction(monkeypatch, tmp_path: Path) -> None:
    _app()
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import ux_responsiveness_trace_paths
    from molecule_editor.gui.error_reporter import _install_semantic_trace_hooks

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    combo = QtWidgets.QComboBox()
    combo.setObjectName("render_style_combo")
    combo.addItems(["default", "pastel"])
    _install_semantic_trace_hooks(combo)
    combo.setCurrentIndex(1)

    paths = ux_responsiveness_trace_paths()
    rows = _summary_rows(Path(paths["responsiveness_summary_csv"]))
    assert len(rows) == 1
    row = rows[0]
    assert row["input_type"] == "tool_combo_change"
    assert row["input_category"] == "discrete"
    assert row["input_subtype"] == "currentIndexChanged"
    metadata = json.loads(row["metadata_json"])
    assert metadata["index"] == 1
    assert metadata["text"] == "pastel"
    performance.reset_perf_trace_for_tests()


def test_analyzer_reports_semantic_change_transactions(tmp_path: Path) -> None:
    from tools.analyze_ux_trace import load_responsiveness_events, render_responsiveness_report

    trace = tmp_path / "responsiveness_events.jsonl"
    rows = [
        {"schema_version": 2, "index": 1, "kind": "ux_input_phase", "phase": "input_received", "input_id": "sem", "input_type": "tool_toggle_change", "input_category": "discrete", "input_name": "box", "burst_id": "", "elapsed_ms": 0, "metadata": {"input_category": "discrete", "input_subtype": "toggled"}},
        {"schema_version": 2, "index": 2, "kind": "ux_input_phase", "phase": "input_accepted", "input_id": "sem", "input_type": "tool_toggle_change", "input_category": "discrete", "input_name": "box", "burst_id": "", "elapsed_ms": 1, "metadata": {"input_category": "discrete", "input_subtype": "toggled"}},
        {"schema_version": 2, "index": 3, "kind": "ux_input_phase", "phase": "first_feedback", "input_id": "sem", "input_type": "tool_toggle_change", "input_category": "discrete", "input_name": "box", "burst_id": "", "elapsed_ms": 2, "metadata": {"input_category": "discrete", "input_subtype": "toggled"}},
        {"schema_version": 2, "index": 4, "kind": "ux_input_phase", "phase": "state_commit", "input_id": "sem", "input_type": "tool_toggle_change", "input_category": "discrete", "input_name": "box", "burst_id": "", "elapsed_ms": 5, "metadata": {"input_category": "discrete", "input_subtype": "toggled"}},
        {"schema_version": 2, "index": 5, "kind": "ux_input_phase", "phase": "settled", "input_id": "sem", "input_type": "tool_toggle_change", "input_category": "discrete", "input_name": "box", "burst_id": "", "elapsed_ms": 6, "metadata": {"input_category": "discrete", "input_subtype": "toggled"}},
    ]
    trace.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

    report = render_responsiveness_report(load_responsiveness_events(tmp_path), top=10)
    assert "Semantic change transactions" in report
    assert "tool_toggle_change" in report
    assert "toggled" in report
