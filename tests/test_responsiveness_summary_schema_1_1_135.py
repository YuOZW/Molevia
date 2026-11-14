from __future__ import annotations

import csv
import json
from pathlib import Path


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_input_category_schema_user_wait_and_effective_latency(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import (
        ux_input_accepted,
        ux_input_first_feedback,
        ux_input_settled,
        ux_input_transaction,
        ux_input_user_wait_end,
        ux_input_user_wait_start,
        ux_responsiveness_trace_paths,
    )

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    with ux_input_transaction("modal_dialog_wait", input_name="WindowBlocked") as tx:
        ux_input_accepted()
        ux_input_first_feedback()
        ux_input_user_wait_start(reason="modal_dialog")
        ux_input_user_wait_end(reason="modal_dialog")
        ux_input_settled()

    paths = ux_responsiveness_trace_paths()
    events = _read_jsonl(Path(paths["responsiveness_events_jsonl"]))
    assert {row["phase"] for row in events if row["input_id"] == tx.input_id} >= {"user_wait_start", "user_wait_end"}
    assert all(row["input_category"] == "user_wait" for row in events if row["input_id"] == tx.input_id)

    with Path(paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    row = rows[0]
    assert row["input_category"] == "user_wait"
    assert row["excluded_from_latency_ranking"] == "1"
    assert row["exclusion_reason"]
    assert row["effective_latency_ms"] != ""
    assert "excluded_user_wait_ms" in row
    assert "frame_visual_commit_p95_ms" in row

    performance.reset_perf_trace_for_tests()


def test_continuous_frame_pacing_columns_are_written(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.ux_responsiveness import (
        ux_input_accepted,
        ux_input_first_feedback,
        ux_input_settled,
        ux_input_transaction,
        ux_input_visual_commit_done,
        ux_input_visual_commit_requested,
        ux_responsiveness_trace_paths,
    )

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    with ux_input_transaction("viewport_drag", input_name="right_drag"):
        ux_input_accepted()
        ux_input_first_feedback()
        for _ in range(3):
            ux_input_visual_commit_requested(surface="viewport")
            ux_input_visual_commit_done(surface="viewport")
        ux_input_settled()

    paths = ux_responsiveness_trace_paths()
    with Path(paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows[0]["input_category"] == "continuous"
    assert rows[0]["gesture_duration_ms"] != ""
    assert rows[0]["frame_visual_commit_p95_ms"] != ""
    assert rows[0]["max_frame_gap_ms"] != ""

    performance.reset_perf_trace_for_tests()
