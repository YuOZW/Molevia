from __future__ import annotations

import json
from pathlib import Path


def _write_events(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def _event(index: int, input_id: str, input_type: str, category: str, phase: str, elapsed: float, **metadata):
    return {
        "schema_version": 2,
        "index": index,
        "kind": "ux_input_phase",
        "phase": phase,
        "input_id": input_id,
        "input_type": input_type,
        "input_category": category,
        "input_name": "unit",
        "burst_id": metadata.pop("burst_id", ""),
        "elapsed_ms": elapsed,
        "metadata": {"input_category": category, **metadata},
    }


def test_analyzer_v3_separates_continuous_user_wait_and_discrete(tmp_path: Path) -> None:
    from tools.analyze_ux_trace import load_responsiveness_events, render_responsiveness_report

    trace = tmp_path / "responsiveness_events.jsonl"
    _write_events(
        trace,
        [
            _event(1, "drag", "viewport_drag", "continuous", "input_received", 0),
            _event(2, "drag", "viewport_drag", "continuous", "first_feedback", 1),
            _event(3, "drag", "viewport_drag", "continuous", "visual_commit_requested", 10),
            _event(4, "drag", "viewport_drag", "continuous", "visual_commit_done", 20),
            _event(5, "drag", "viewport_drag", "continuous", "visual_commit_requested", 50),
            _event(6, "drag", "viewport_drag", "continuous", "visual_commit_done", 60),
            _event(7, "drag", "viewport_drag", "continuous", "settled", 5000),
            _event(8, "wait", "modal_dialog_wait", "user_wait", "input_received", 0, excluded_from_latency_ranking=True),
            _event(9, "wait", "modal_dialog_wait", "user_wait", "user_wait_start", 1, excluded_from_latency_ranking=True),
            _event(10, "wait", "modal_dialog_wait", "user_wait", "user_wait_end", 3000, excluded_from_latency_ranking=True),
            _event(11, "wait", "modal_dialog_wait", "user_wait", "settled", 3001, excluded_from_latency_ranking=True),
            _event(12, "tab", "tab_switch_change", "discrete", "input_received", 0),
            _event(13, "tab", "tab_switch_change", "discrete", "first_feedback", 1),
            _event(14, "tab", "tab_switch_change", "discrete", "visual_commit_done", 12),
            _event(15, "tab", "tab_switch_change", "discrete", "settled", 14),
        ],
    )
    events = load_responsiveness_events(trace)
    report = render_responsiveness_report(events, top=10)
    assert "Input responsiveness transactions v3" in report
    assert "Continuous gesture frame pacing" in report
    assert "User wait / excluded intervals" in report
    assert "Least responsive non-excluded individual inputs" in report
    # The long drag settled duration is not placed in the non-excluded bottleneck table.
    least = report.split("### Least responsive non-excluded individual inputs", 1)[1]
    assert "viewport_drag:unit" not in least
    assert "modal_dialog_wait:unit" not in least
    assert "tab_switch_change:unit" in least
