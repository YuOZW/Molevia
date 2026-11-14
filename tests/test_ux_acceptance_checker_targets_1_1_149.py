from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


def _event(index: int, input_id: str, input_type: str, category: str, phase: str, elapsed: float, **metadata: object) -> dict[str, object]:
    return {
        "schema_version": 4,
        "index": index,
        "kind": "ux_input_phase",
        "phase": phase,
        "input_id": input_id,
        "input_type": input_type,
        "input_category": category,
        "input_name": input_type,
        "burst_id": str(metadata.pop("burst_id", "")),
        "elapsed_ms": elapsed,
        "metadata": {"input_category": category, **metadata},
    }


def _write_responsiveness(path: Path, rows: list[dict[str, object]]) -> None:
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def _write_perf_span(path: Path, *, duration_ms: float) -> None:
    now = datetime(2026, 6, 20, 12, 0, tzinfo=timezone.utc)
    row = {
        "index": 1,
        "timestamp_iso": (now + timedelta(milliseconds=duration_ms)).isoformat(),
        "kind": "span",
        "name": "gui.molecule_view.build_crystal_overlay_category",
        "duration_ms": duration_ms,
        "thread_id": "main",
        "metadata": {"category": "contacts"},
    }
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")


def _passing_trace(root: Path) -> None:
    rows = [
        _event(1, "tree", "tree_navigation", "continuous", "input_received", 0, burst_id="tree_burst_1"),
        _event(2, "tree", "tree_navigation", "continuous", "first_feedback", 1, burst_id="tree_burst_1"),
        _event(3, "tree", "tree_navigation", "continuous", "visual_commit_done", 40, burst_id="tree_burst_1"),
        _event(4, "tree", "tree_navigation", "continuous", "settled", 42, burst_id="tree_burst_1", tree_keypress_count=6),
        _event(5, "commit", "tree_navigation_final_commit", "commit_after_burst", "input_received", 0, burst_id="tree_burst_1", parent_input_id="tree"),
        _event(6, "commit", "tree_navigation_final_commit", "commit_after_burst", "first_feedback", 1, burst_id="tree_burst_1", parent_input_id="tree"),
        _event(7, "commit", "tree_navigation_final_commit", "commit_after_burst", "visual_commit_done", 90, burst_id="tree_burst_1", parent_input_id="tree", final_commit_latency_ms=90),
        _event(8, "commit", "tree_navigation_final_commit", "commit_after_burst", "settled", 92, burst_id="tree_burst_1", parent_input_id="tree", final_commit_latency_ms=90),
        _event(9, "open", "file_open_async_result", "discrete", "input_received", 0),
        _event(10, "open", "file_open_async_result", "discrete", "first_feedback", 1),
        _event(11, "open", "file_open_async_result", "discrete", "visual_commit_done", 120),
        _event(12, "open", "file_open_async_result", "discrete", "settled", 130),
        _event(13, "first", "file_open_first_structure_visible", "discrete", "input_received", 0, parent_input_id="open"),
        _event(14, "first", "file_open_first_structure_visible", "discrete", "first_feedback", 1, parent_input_id="open"),
        _event(15, "first", "file_open_first_structure_visible", "discrete", "visual_commit_done", 100, parent_input_id="open"),
        _event(16, "first", "file_open_first_structure_visible", "discrete", "settled", 101, parent_input_id="open"),
        _event(17, "drag", "viewport_drag", "continuous", "input_received", 0),
        _event(18, "drag", "viewport_drag", "continuous", "first_feedback", 1),
        _event(19, "drag", "viewport_drag", "continuous", "visual_commit_requested", 10),
        _event(20, "drag", "viewport_drag", "continuous", "visual_commit_done", 18),
        _event(21, "drag", "viewport_drag", "continuous", "visual_commit_requested", 26),
        _event(22, "drag", "viewport_drag", "continuous", "visual_commit_done", 34),
        _event(23, "drag", "viewport_drag", "continuous", "settled", 200),
        _event(24, "overlay", "crystal_overlay_toggle_change", "discrete", "input_received", 0),
        _event(25, "overlay", "crystal_overlay_toggle_change", "discrete", "first_feedback", 1),
        _event(26, "overlay", "crystal_overlay_toggle_change", "discrete", "visual_commit_done", 55),
        _event(27, "overlay", "crystal_overlay_toggle_change", "discrete", "settled", 58),
    ]
    _write_responsiveness(root / "responsiveness_events.jsonl", rows)
    _write_perf_span(root / "events.jsonl", duration_ms=80)


def test_acceptance_checker_passes_balanced_profile(tmp_path: Path) -> None:
    from tools.check_ux_responsiveness import evaluate_trace, render_acceptance_report

    _passing_trace(tmp_path)
    result = evaluate_trace(tmp_path)
    report = render_acceptance_report(result)

    assert result.passed
    assert "Verdict: **PASS**" in report
    assert "Tree navigation lazy resolve count" in report
    assert "File open first structure visible p95" in report
    assert "Viewport drag max frame gap" in report


def test_acceptance_checker_reports_failures_and_baseline_deltas(tmp_path: Path) -> None:
    from tools.check_ux_responsiveness import evaluate_trace, render_acceptance_report

    baseline = tmp_path / "baseline"
    current = tmp_path / "current"
    baseline.mkdir()
    current.mkdir()
    _passing_trace(baseline)
    _passing_trace(current)

    rows = [json.loads(line) for line in (current / "responsiveness_events.jsonl").read_text(encoding="utf-8").splitlines()]
    for row in rows:
        if row["input_id"] == "tree":
            row["metadata"]["lazy_resolve_count"] = 2
        if row["input_id"] == "drag" and row["phase"] == "visual_commit_done" and row["elapsed_ms"] == 34:
            row["elapsed_ms"] = 220
    _write_responsiveness(current / "responsiveness_events.jsonl", rows)

    result = evaluate_trace(current)
    before = evaluate_trace(baseline)
    report = render_acceptance_report(result, baseline=before)

    assert result.failed
    assert "Verdict: **FAIL**" in report
    assert "Tree navigation lazy resolve count" in report
    assert "Baseline comparison" in report
    assert "viewport_drag_max_frame_gap_ms" in report
