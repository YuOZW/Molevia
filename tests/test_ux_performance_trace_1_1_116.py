from __future__ import annotations

import json
from pathlib import Path


def test_ux_trace_enables_perf_trace_and_writes_slow_events(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance

    performance.reset_perf_trace_for_tests()
    monkeypatch.delenv("MOLEVIA_PERF_TRACE", raising=False)
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))
    monkeypatch.setenv("MOLEVIA_PERF_SLOW_SPAN_MS", "10")

    performance.perf_record_duration("unit.ux.slow", 25.0, detail="slow")
    performance.perf_record_duration("unit.ux.fast", 1.0, detail="fast")
    summary = performance.flush_perf_summary()
    paths = performance.perf_trace_paths()

    assert summary["spans"]["unit.ux.slow"]["count"] == 1
    assert Path(paths["slow_events_jsonl"]).is_file()
    assert Path(paths["slow_events_csv"]).is_file()

    slow_lines = Path(paths["slow_events_jsonl"]).read_text(encoding="utf-8").splitlines()
    assert len(slow_lines) == 1
    row = json.loads(slow_lines[0])
    assert row["name"] == "unit.ux.slow"
    assert row["threshold_ms"] == 10.0
    assert summary["slow_event_count"] == 1

    performance.reset_perf_trace_for_tests()


def test_ux_trace_paths_include_slow_outputs(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))
    paths = performance.perf_trace_paths()

    assert "slow_events_jsonl" in paths
    assert "slow_events_csv" in paths
    assert Path(paths["metadata_json"]).read_text(encoding="utf-8")

    performance.reset_perf_trace_for_tests()
