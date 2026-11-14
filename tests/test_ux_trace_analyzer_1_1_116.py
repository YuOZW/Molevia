from __future__ import annotations

import json
from pathlib import Path

from tools.analyze_ux_trace import categorize_slow_events, render_ux_plan, render_ux_report, write_category_csv
from tools.analyze_perf_trace import load_trace_events


def _event(index: int, name: str, end_ms: float, duration_ms: float, *, metadata: dict | None = None) -> dict:
    seconds = end_ms / 1000.0
    return {
        "schema_version": 1,
        "index": index,
        "timestamp_iso": f"2026-06-13T00:00:{seconds:06.3f}+00:00",
        "kind": "span",
        "name": name,
        "duration_ms": duration_ms,
        "pid": 1,
        "thread_id": 11,
        "thread_name": "MainThread",
        "metadata": metadata or {},
    }


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(row, sort_keys=True) for row in rows) + "\n", encoding="utf-8")


def test_ux_trace_analyzer_categorizes_slow_spans_and_generates_plan(tmp_path: Path) -> None:
    session = tmp_path / "session_20260613_000000_pid1"
    session.mkdir()
    _write_jsonl(
        session / "events.jsonl",
        [
            _event(1, "gui.file_actions.display_molecule_from_tree", 100.0, 80.0),
            _event(2, "gui.molecule_view.refresh_scene", 220.0, 70.0),
            _event(3, "gui.qt.notify", 300.0, 65.0, metadata={"event_name": "KeyPress", "receiver_class": "QTreeWidget", "operation_name": "tree_navigation", "operation_root_name": "tree_navigation"}),
            _event(4, "fast.span", 310.0, 2.0),
        ],
    )

    events = load_trace_events(session)
    categories = categorize_slow_events(events, threshold_ms=50.0)
    assert "display_switch" in categories
    assert "rendering" in categories
    assert "qt_event" in categories

    report = render_ux_report(events, threshold_ms=50.0)
    assert "Molevia UX latency report" in report
    assert "Slow Qt event handlers" in report
    assert "Slow operation context" in report
    assert "tree_navigation" in report
    assert "QTreeWidget" in report

    plan = render_ux_plan(events, threshold_ms=50.0)
    assert "Implementation order" in plan
    assert "ツリー選択" in plan

    csv_path = tmp_path / "categories.csv"
    write_category_csv(events, csv_path, threshold_ms=50.0)
    assert "version_hint" in csv_path.read_text(encoding="utf-8")
