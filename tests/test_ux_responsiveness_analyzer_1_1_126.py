from __future__ import annotations

import json
from pathlib import Path

from tools.analyze_ux_trace import (
    load_responsiveness_events,
    render_responsiveness_report,
    responsiveness_input_summaries,
    responsiveness_type_stats,
)


def _row(index: int, phase: str, input_id: str, elapsed_ms: float, **metadata: object) -> dict:
    return {
        "schema_version": 1,
        "index": index,
        "timestamp_iso": f"2026-06-20T00:00:00.{index:03d}+00:00",
        "kind": "ux_input_phase",
        "phase": phase,
        "input_id": input_id,
        "input_type": "tree_key_repeat",
        "input_name": "KeyDown",
        "burst_id": "burst-1",
        "elapsed_ms": elapsed_ms,
        "metadata": {"operation_name": "tree_navigation", **metadata},
    }


def test_responsiveness_analyzer_ranks_inputs_by_follow_up_latency(tmp_path: Path) -> None:
    session = tmp_path / "session_20260620_000000_pid1"
    session.mkdir()
    rows = [
        _row(1, "input_received", "in1", 0.0),
        _row(2, "first_feedback", "in1", 12.0),
        _row(3, "state_commit", "in1", 35.0),
        _row(4, "visual_commit_done", "in1", 92.0),
        _row(5, "settled", "in1", 105.0),
        _row(6, "input_received", "in2", 0.0),
        _row(7, "blocked", "in2", 30.0, reason="lazy_resolve"),
        _row(8, "first_feedback", "in2", 70.0),
        _row(9, "backlog", "in2", 80.0, depth=4),
        _row(10, "coalesced", "in2", 81.0, count=3),
        _row(11, "visual_commit_done", "in2", 160.0),
        _row(12, "settled", "in2", 180.0),
    ]
    (session / "responsiveness_events.jsonl").write_text(
        "\n".join(json.dumps(row, sort_keys=True) for row in rows) + "\n",
        encoding="utf-8",
    )

    events = load_responsiveness_events(session)
    summaries = responsiveness_input_summaries(events)
    assert len(summaries) == 2
    slow = next(row for row in summaries if row["input_id"] == "in2")
    assert slow["blocked_input_event_count"] == 1
    assert slow["coalesced_input_count"] == 3
    assert slow["max_backlog_depth"] == 4

    stats = responsiveness_type_stats(events)
    assert stats[0]["input_type"] == "tree_key_repeat"
    assert stats[0]["blocked_input_event_count"] == 1
    assert stats[0]["max_backlog_depth"] == 4

    report = render_responsiveness_report(events)
    assert "Input responsiveness transactions" in report
    assert "Latency by input type" in report
    assert "Least responsive individual inputs" in report
    assert "tree_key_repeat" in report
    assert "lazy_resolve" not in report  # detailed reasons stay in jsonl, table stays compact
