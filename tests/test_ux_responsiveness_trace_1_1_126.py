from __future__ import annotations

import csv
import json
from pathlib import Path


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_ux_input_transaction_writes_phase_events_and_summary(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import (
        flush_ux_responsiveness_summary,
        ux_input_accepted,
        ux_input_backlog_depth,
        ux_input_coalesced,
        ux_input_first_feedback,
        ux_input_state_commit,
        ux_input_transaction,
        ux_input_visual_commit_done,
        ux_input_visual_commit_requested,
        ux_responsiveness_trace_paths,
    )

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    with performance.ux_operation("tree_navigation", item_title="step 3"):
        with ux_input_transaction("tree_key_repeat", input_name="KeyDown", burst_id="burst-a", item_title="step 3") as tx:
            ux_input_accepted(reason="navigation_key")
            ux_input_first_feedback(surface="tree_highlight")
            ux_input_coalesced(4, queue="tree_selection")
            ux_input_backlog_depth(5, queue="tree_selection")
            ux_input_state_commit(surface="current_molecule")
            ux_input_visual_commit_requested(surface="viewport")
            ux_input_visual_commit_done(surface="viewport")

    paths = ux_responsiveness_trace_paths()
    rows = _read_jsonl(Path(paths["responsiveness_events_jsonl"]))
    phases = [row["phase"] for row in rows]
    assert phases[:2] == ["input_received", "input_accepted"]
    assert "first_feedback" in phases
    assert "visual_commit_done" in phases
    assert phases[-1] == "settled"
    assert all(row["input_id"] == tx.input_id for row in rows)
    assert rows[0]["metadata"]["operation_name"] == "tree_navigation"

    with Path(paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
        summary_rows = list(csv.DictReader(fh))
    assert len(summary_rows) == 1
    summary = summary_rows[0]
    assert summary["input_id"] == tx.input_id
    assert summary["input_type"] == "tree_key_repeat"
    assert summary["operation_name"] == "tree_navigation"
    assert summary["coalesced_input_count"] == "4"
    assert summary["max_backlog_depth"] == "5"
    assert summary["input_to_first_feedback_ms"] != ""
    assert summary["input_to_visual_commit_ms"] != ""

    aggregate = flush_ux_responsiveness_summary()
    assert aggregate["transaction_count"] == 1
    assert aggregate["inputs"]["tree_key_repeat"]["count"] == 1

    performance.reset_perf_trace_for_tests()


def test_perf_events_inside_input_context_receive_input_metadata(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import ux_input_first_feedback, ux_input_transaction

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    with ux_input_transaction("viewport_mouse_drag", input_name="MouseMove") as tx:
        ux_input_first_feedback(surface="viewport")
        performance.perf_record_duration("unit.render", 3.0)

    rows = _read_jsonl(Path(performance.perf_trace_paths()["events_jsonl"]))
    span = next(row for row in rows if row["name"] == "unit.render")
    assert span["metadata"]["input_id"] == tx.input_id
    assert span["metadata"]["input_type"] == "viewport_mouse_drag"

    performance.reset_perf_trace_for_tests()


def test_ux_responsiveness_paths_are_exposed_from_perf_trace(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    paths = performance.perf_trace_paths()
    assert "responsiveness_events_jsonl" in paths
    assert "responsiveness_summary_csv" in paths
    assert "responsiveness_summary_json" in paths

    performance.reset_perf_trace_for_tests()
