from __future__ import annotations

import csv
import json
from pathlib import Path


SUMMARY_FIELDS = [
    "input_id",
    "input_type",
    "input_category",
    "input_subtype",
    "input_name",
    "burst_id",
    "gesture_id",
    "interaction_id",
    "parent_input_id",
    "commit_input_id",
    "operation_id",
    "operation_name",
    "operation_root_name",
    "input_to_first_feedback_ms",
    "input_to_state_commit_ms",
    "input_to_visual_commit_ms",
    "input_to_settled_ms",
    "effective_latency_ms",
    "excluded_from_latency_ranking",
    "exclusion_reason",
    "excluded_user_wait_ms",
    "gesture_duration_ms",
    "frame_visual_commit_p50_ms",
    "frame_visual_commit_p95_ms",
    "frame_visual_commit_max_ms",
    "max_frame_gap_ms",
    "missed_frame_count_33ms",
    "missed_frame_count_50ms",
    "max_backlog_depth",
    "coalesced_input_count",
    "dropped_input_count",
    "stale_visual_commit_count",
    "blocked_input_event_count",
    "final_committed_count",
    "tree_keypress_count",
    "final_commit_latency_ms",
    "lazy_resolve_count",
    "metadata_json",
]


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


def _write_summary(path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SUMMARY_FIELDS)
        writer.writeheader()
        writer.writerow(
            {
                "input_id": "click",
                "input_type": "tool_button_click",
                "input_category": "discrete",
                "input_name": "unit",
                "input_to_first_feedback_ms": "1.0",
                "input_to_visual_commit_ms": "12.0",
                "input_to_settled_ms": "14.0",
                "effective_latency_ms": "14.0",
                "excluded_from_latency_ranking": "0",
                "excluded_user_wait_ms": "0.0",
                "metadata_json": "{}",
            }
        )


def test_quality_checker_validates_required_files_and_schema(tmp_path: Path) -> None:
    from tools.check_ux_trace_quality import render_quality_report, schema_gaps, trace_file_presence

    _write_events(
        tmp_path / "responsiveness_events.jsonl",
        [
            _event(1, "click", "tool_button_click", "discrete", "input_received", 0),
            _event(2, "click", "tool_button_click", "discrete", "first_feedback", 1),
            _event(3, "click", "tool_button_click", "discrete", "visual_commit_done", 12),
            _event(4, "click", "tool_button_click", "discrete", "settled", 14),
        ],
    )
    _write_summary(tmp_path / "responsiveness_summary.csv")

    assert trace_file_presence(tmp_path) == {
        "responsiveness_events.jsonl": True,
        "responsiveness_summary.csv": True,
    }
    gaps = schema_gaps(tmp_path)
    assert gaps["event_missing_fields"] == []
    assert gaps["summary_missing_fields"] == []
    report = render_quality_report(tmp_path)
    assert "Required trace files" in report
    assert "Schema check" in report
    assert "PASS: trace quality is sufficient" in report


def test_quality_checker_flags_missing_summary_and_user_wait_not_excluded(tmp_path: Path) -> None:
    from tools.check_ux_trace_quality import render_quality_report

    _write_events(
        tmp_path / "responsiveness_events.jsonl",
        [
            _event(1, "wait", "modal_dialog_wait", "user_wait", "input_received", 0),
            _event(2, "wait", "modal_dialog_wait", "user_wait", "user_wait_start", 1),
            _event(3, "wait", "modal_dialog_wait", "user_wait", "user_wait_end", 2000),
            _event(4, "wait", "modal_dialog_wait", "user_wait", "settled", 2001),
        ],
    )

    report = render_quality_report(tmp_path)
    assert "responsiveness_summary.csv` | missing" in report
    assert "modal wait not excluded" in report
    assert "REVIEW: responsiveness_summary.csv is missing" in report
