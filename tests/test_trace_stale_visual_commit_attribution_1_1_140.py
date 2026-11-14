from __future__ import annotations

import csv
import json
from pathlib import Path


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_stale_visual_commit_is_excluded_and_not_counted_as_visual_latency(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import (
        ux_input_first_feedback,
        ux_input_transaction,
        ux_input_visual_commit_done,
        ux_input_visual_commit_requested,
        ux_responsiveness_trace_paths,
    )

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))
    monkeypatch.setenv("MOLEVIA_UX_ACTIVE_INPUT_TTL_MS", "10")

    with ux_input_transaction("tool_button_click", input_name="open_preferences") as tx:
        ux_input_first_feedback(surface="button_pressed")
        ux_input_visual_commit_requested(surface="viewport", source="old_button")
        # Simulate a deferred render that returns long after the button input.
        assert tx.visual_commit_request_times
        tx.visual_commit_request_times[0] -= 1000.0
        ux_input_visual_commit_done(surface="viewport", source="unrelated_late_render")

    paths = ux_responsiveness_trace_paths()
    events = _read_jsonl(Path(paths["responsiveness_events_jsonl"]))
    phases = [row["phase"] for row in events]
    assert "stale_commit" in phases
    assert "visual_commit_done" not in phases

    with Path(paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    row = rows[0]
    assert row["input_type"] == "tool_button_click"
    assert row["excluded_from_latency_ranking"] == "1"
    assert row["exclusion_reason"] == "stale_visual_commit_attribution"
    assert row["stale_visual_commit_count"] == "1"
    assert row["input_to_visual_commit_ms"] == ""
    assert "stale_visual_commit_request_ttl" in row["metadata_json"]

    performance.reset_perf_trace_for_tests()


def _event(index: int, input_id: str, input_type: str, category: str, phase: str, elapsed: float, **metadata: object) -> dict[str, object]:
    return {
        "schema_version": 3,
        "index": index,
        "kind": "ux_input_phase",
        "phase": phase,
        "input_id": input_id,
        "input_type": input_type,
        "input_category": category,
        "input_name": "unit",
        "burst_id": "",
        "elapsed_ms": elapsed,
        "metadata": {"input_category": category, **metadata},
    }


def _write_events(path: Path, rows: list[dict[str, object]]) -> None:
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def test_analyzer_reports_stale_visual_commit_as_measurement_noise(tmp_path: Path) -> None:
    from tools.analyze_ux_trace import load_responsiveness_events, measurement_quality_details, render_responsiveness_report

    trace = tmp_path / "responsiveness_events.jsonl"
    _write_events(
        trace,
        [
            _event(1, "click", "tool_button_click", "discrete", "input_received", 0),
            _event(2, "click", "tool_button_click", "discrete", "first_feedback", 1),
            _event(3, "click", "tool_button_click", "discrete", "visual_commit_requested", 2),
            _event(
                4,
                "click",
                "tool_button_click",
                "discrete",
                "stale_commit",
                17000,
                reason="stale_visual_commit_request_ttl",
                excluded_from_latency_ranking=True,
                exclusion_reason="stale_visual_commit_attribution",
                measurement_warnings=["stale_visual_commit_request_ttl"],
            ),
            _event(
                5,
                "click",
                "tool_button_click",
                "discrete",
                "settled",
                17001,
                excluded_from_latency_ranking=True,
                exclusion_reason="stale_visual_commit_attribution",
                measurement_warnings=["stale_visual_commit_request_ttl"],
            ),
            _event(6, "real", "file_open_async_result", "discrete", "input_received", 0),
            _event(7, "real", "file_open_async_result", "discrete", "first_feedback", 1),
            _event(8, "real", "file_open_async_result", "discrete", "visual_commit_done", 400),
            _event(9, "real", "file_open_async_result", "discrete", "settled", 401),
        ],
    )
    events = load_responsiveness_events(trace)
    details = measurement_quality_details(events)
    report = render_responsiveness_report(events, top=10)

    assert details["stale_visual_commit_event_count"] == 1
    assert "Stale visual commit attribution" in report
    assert "stale_visual_commit_request_ttl" in report
    least = report.split("### Least responsive non-excluded individual inputs", 1)[1]
    assert "tool_button_click:unit" not in least
    assert "file_open_async_result:unit" in least
