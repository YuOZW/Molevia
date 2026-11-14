from __future__ import annotations

import json
from pathlib import Path


def test_quality_checker_reports_score_and_warnings(tmp_path: Path) -> None:
    from tools.check_ux_trace_quality import render_quality_report

    events = tmp_path / "responsiveness_events.jsonl"
    rows = [
        {
            "schema_version": 2,
            "index": 1,
            "kind": "ux_input_phase",
            "phase": "input_received",
            "input_id": "in1",
            "input_type": "tool_button_click",
            "input_category": "discrete",
            "input_name": "MouseButtonRelease",
            "burst_id": "",
            "elapsed_ms": 0,
            "metadata": {"input_category": "discrete"},
        },
        {
            "schema_version": 2,
            "index": 2,
            "kind": "ux_input_phase",
            "phase": "first_feedback",
            "input_id": "in1",
            "input_type": "tool_button_click",
            "input_category": "discrete",
            "input_name": "MouseButtonRelease",
            "burst_id": "",
            "elapsed_ms": 1,
            "metadata": {"input_category": "discrete"},
        },
        {
            "schema_version": 2,
            "index": 3,
            "kind": "ux_input_phase",
            "phase": "visual_commit_requested",
            "input_id": "in1",
            "input_type": "tool_button_click",
            "input_category": "discrete",
            "input_name": "MouseButtonRelease",
            "burst_id": "",
            "elapsed_ms": 2,
            "metadata": {"input_category": "discrete"},
        },
    ]
    events.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    report = render_quality_report(tmp_path)
    assert "Molevia UX trace quality check" in report
    assert "Trace quality score" in report
    assert "missing visual_commit_done" in report
