from __future__ import annotations

import csv
import json
from pathlib import Path


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _event(index: int, input_id: str, input_type: str, category: str, phase: str, elapsed: float, **metadata):
    burst_id = metadata.pop("burst_id", "tree_burst_000001")
    return {
        "schema_version": 2,
        "index": index,
        "kind": "ux_input_phase",
        "phase": phase,
        "input_id": input_id,
        "input_type": input_type,
        "input_category": category,
        "input_name": metadata.pop("input_name", "unit"),
        "burst_id": burst_id,
        "elapsed_ms": elapsed,
        "metadata": {"input_category": category, "burst_id": burst_id, **metadata},
    }


def test_tree_burst_and_final_commit_are_separate_linked_summaries(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import (
        flush_ux_responsiveness_summary,
        ux_input_accepted,
        ux_input_begin,
        ux_input_blocked,
        ux_input_coalesced,
        ux_input_context,
        ux_input_first_feedback,
        ux_input_settled_if_no_pending,
        ux_input_state_commit,
        ux_input_update_metadata,
        ux_responsiveness_trace_paths,
    )

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    burst = ux_input_begin(
        "tree_navigation",
        input_name="KeyRepeat",
        burst_id="tree_burst_000123",
        input_category="continuous",
        input_subtype="tree_key_repeat_burst",
        gesture_id="tree_burst_000123",
        tree_keypress_count=0,
    )
    with ux_input_context(burst):
        ux_input_accepted(surface="tree_key_repeat")
        ux_input_first_feedback(surface="tree_highlight")
        ux_input_update_metadata(tree_keypress_count=4)
        ux_input_coalesced(3, queue="tree_key_repeat")
        ux_input_blocked(reason="gaussian_lazy_resolve_during_tree_navigation", section="orbital_analysis")

    commit = ux_input_begin(
        "tree_navigation_final_commit",
        input_name="FinalSelection",
        burst_id="tree_burst_000123",
        input_category="commit_after_burst",
        input_subtype="tree_key_release_final_commit",
        gesture_id="tree_burst_000123",
        parent_input_id=burst.input_id,
        tree_keypress_count=4,
    )
    with ux_input_context(burst):
        ux_input_update_metadata(commit_input_id=commit.input_id)
        ux_input_state_commit(surface="tree_key_repeat_burst_final_commit_linked", commit_input_id=commit.input_id)
    ux_input_settled_if_no_pending(burst, surface="tree_navigation_burst", reason="key_release")
    with ux_input_context(commit):
        ux_input_accepted(surface="tree_final_commit")
        ux_input_first_feedback(surface="tree_final_commit")
        ux_input_state_commit(surface="tree_selection_display", parent_input_id=burst.input_id)
    ux_input_settled_if_no_pending(commit, surface="tree_selection_display", reason="tree_final_commit_complete")

    summary = flush_ux_responsiveness_summary()
    assert summary["inputs"]["tree_navigation"]["count"] == 1
    assert summary["inputs"]["tree_navigation_final_commit"]["count"] == 1

    paths = ux_responsiveness_trace_paths()
    with Path(paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    by_type = {row["input_type"]: row for row in rows}
    assert by_type["tree_navigation"]["burst_id"] == "tree_burst_000123"
    assert by_type["tree_navigation"]["commit_input_id"] == commit.input_id
    assert by_type["tree_navigation"]["tree_keypress_count"] == "4"
    assert by_type["tree_navigation"]["lazy_resolve_count"] == "1"
    assert by_type["tree_navigation_final_commit"]["input_category"] == "commit_after_burst"
    assert by_type["tree_navigation_final_commit"]["parent_input_id"] == burst.input_id
    assert by_type["tree_navigation_final_commit"]["tree_keypress_count"] == "4"

    events = _read_jsonl(Path(paths["responsiveness_events_jsonl"]))
    assert {row["input_id"] for row in events if row["burst_id"] == "tree_burst_000123"} == {burst.input_id, commit.input_id}
    performance.reset_perf_trace_for_tests()


def test_tree_burst_analyzer_groups_burst_and_commit_rows(tmp_path: Path) -> None:
    from tools.analyze_ux_trace import load_responsiveness_events, render_responsiveness_report, tree_burst_summaries

    trace = tmp_path / "responsiveness_events.jsonl"
    rows = [
        _event(1, "burst", "tree_navigation", "continuous", "input_received", 0, tree_keypress_count=3),
        _event(2, "burst", "tree_navigation", "continuous", "first_feedback", 1, tree_keypress_count=3),
        _event(3, "burst", "tree_navigation", "continuous", "coalesced", 2, count=2, tree_keypress_count=3),
        _event(4, "burst", "tree_navigation", "continuous", "blocked", 3, reason="gaussian_lazy_resolve_during_tree_navigation", tree_keypress_count=3),
        _event(5, "burst", "tree_navigation", "continuous", "state_commit", 4, commit_input_id="commit", tree_keypress_count=3),
        _event(6, "burst", "tree_navigation", "continuous", "settled", 5, commit_input_id="commit", tree_keypress_count=3),
        _event(7, "commit", "tree_navigation_final_commit", "commit_after_burst", "input_received", 0, parent_input_id="burst", tree_keypress_count=3),
        _event(8, "commit", "tree_navigation_final_commit", "commit_after_burst", "first_feedback", 1, parent_input_id="burst", tree_keypress_count=3),
        _event(9, "commit", "tree_navigation_final_commit", "commit_after_burst", "state_commit", 32, parent_input_id="burst", tree_keypress_count=3),
        _event(10, "commit", "tree_navigation_final_commit", "commit_after_burst", "settled", 40, parent_input_id="burst", tree_keypress_count=3),
    ]
    trace.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    events = load_responsiveness_events(tmp_path)
    tree_rows = tree_burst_summaries(events)
    assert len(tree_rows) == 1
    row = tree_rows[0]
    assert row["burst_id"] == "tree_burst_000001"
    assert row["keypress_count"] == 3
    assert row["final_commit_count"] == 1
    assert row["blocked_during_burst"] == 1
    assert row["lazy_resolve_during_burst"] == 1
    assert row["commit_input_id"] == "commit"

    report = render_responsiveness_report(events, top=10)
    assert "Tree key repeat burst" in report
    assert "keypresses" in report
    assert "final commit latency ms" in report
    assert "lazy burst/commit" in report
    assert "`commit`" in report


def test_tree_navigation_static_final_commit_wiring_is_present() -> None:
    root = Path(__file__).resolve().parents[1]
    tree_text = (root / "molecule_editor" / "gui" / "main_window_tree_selection.py").read_text(encoding="utf-8")
    ux_text = (root / "molecule_editor" / "core" / "ux_responsiveness.py").read_text(encoding="utf-8")
    analyzer_text = (root / "tools" / "analyze_ux_trace.py").read_text(encoding="utf-8")

    assert "tree_navigation_final_commit" in tree_text
    assert "parent_input_id=burst_context.input_id" in tree_text
    assert "commit_input_id=commit_context.input_id" in tree_text
    assert "def ux_input_update_metadata" in ux_text
    assert "def tree_burst_summaries" in analyzer_text
