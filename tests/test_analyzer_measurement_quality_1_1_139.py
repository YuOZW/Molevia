from __future__ import annotations

import json
from pathlib import Path


def _event(index: int, input_id: str, input_type: str, category: str, phase: str, elapsed: float, **metadata: object) -> dict[str, object]:
    return {
        "schema_version": 2,
        "index": index,
        "kind": "ux_input_phase",
        "phase": phase,
        "input_id": input_id,
        "input_type": input_type,
        "input_category": category,
        "input_name": "unit",
        "burst_id": str(metadata.pop("burst_id", "")),
        "elapsed_ms": elapsed,
        "metadata": {"input_category": category, **metadata},
    }


def _write_events(path: Path, rows: list[dict[str, object]]) -> None:
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def test_analyzer_reports_measurement_quality_and_incomplete_transactions(tmp_path: Path) -> None:
    from tools.analyze_ux_trace import load_responsiveness_events, measurement_quality_warnings, render_responsiveness_report

    trace = tmp_path / "responsiveness_events.jsonl"
    _write_events(
        trace,
        [
            _event(1, "bad", "tool_button_click", "discrete", "input_received", 0),
            _event(2, "bad", "tool_button_click", "discrete", "first_feedback", 1),
            _event(3, "bad", "tool_button_click", "discrete", "visual_commit_requested", 2),
            _event(4, "drag", "viewport_drag", "continuous", "input_received", 0),
            _event(5, "drag", "viewport_drag", "continuous", "first_feedback", 1),
            _event(6, "drag", "viewport_drag", "continuous", "settled", 5000),
            _event(7, "wait", "modal_dialog_wait", "user_wait", "input_received", 0),
            _event(8, "wait", "modal_dialog_wait", "user_wait", "settled", 2000),
        ],
    )
    events = load_responsiveness_events(trace)
    warnings = measurement_quality_warnings(events)
    report = render_responsiveness_report(events, top=10)

    assert any("continuous input ranked by settled risk" in warning for warning in warnings)
    assert any("modal wait not excluded" in warning for warning in warnings)
    assert "Measurement quality" in report
    assert "Trace quality score" in report
    assert "Missing or incomplete transactions" in report
    assert "missing_visual_commit_done" in report


def test_analyzer_does_not_rank_continuous_by_settled_in_bottleneck_table(tmp_path: Path) -> None:
    from tools.analyze_ux_trace import load_responsiveness_events, render_responsiveness_report

    trace = tmp_path / "responsiveness_events.jsonl"
    _write_events(
        trace,
        [
            _event(1, "drag", "viewport_drag", "continuous", "input_received", 0),
            _event(2, "drag", "viewport_drag", "continuous", "first_feedback", 1),
            _event(3, "drag", "viewport_drag", "continuous", "visual_commit_requested", 10),
            _event(4, "drag", "viewport_drag", "continuous", "visual_commit_done", 20),
            _event(5, "drag", "viewport_drag", "continuous", "visual_commit_requested", 40),
            _event(6, "drag", "viewport_drag", "continuous", "visual_commit_done", 50),
            _event(7, "drag", "viewport_drag", "continuous", "settled", 8000),
            _event(8, "click", "tool_button_click", "discrete", "input_received", 0),
            _event(9, "click", "tool_button_click", "discrete", "first_feedback", 1),
            _event(10, "click", "tool_button_click", "discrete", "visual_commit_done", 25),
            _event(11, "click", "tool_button_click", "discrete", "settled", 26),
        ],
    )
    report = render_responsiveness_report(load_responsiveness_events(trace), top=10)
    least = report.split("### Least responsive non-excluded individual inputs", 1)[1]
    assert "viewport_drag:unit" not in least
    assert "tool_button_click:unit" in least
