from __future__ import annotations

import json
from pathlib import Path
import zipfile

from tools.analyze_perf_trace import analyze_events, load_trace_events, render_markdown, write_summary_csv


def _event(index: int, name: str, end_ms: float, duration_ms: float, *, metadata: dict | None = None) -> dict:
    # All events are on the same thread.  The timestamp is the span exit time,
    # matching molecule_editor.core.performance.PerformanceTrace.
    seconds = end_ms / 1000.0
    return {
        "schema_version": 1,
        "index": index,
        "timestamp_iso": f"2026-06-13T00:00:{seconds:06.3f}+00:00",
        "kind": "span",
        "name": name,
        "duration_ms": duration_ms,
        "pid": 1,
        "thread_id": 11,
        "thread_name": "MainThread",
        "metadata": metadata or {},
    }


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(row, sort_keys=True) for row in rows) + "\n", encoding="utf-8")


def test_perf_trace_analyzer_computes_exclusive_time_and_duplicates(tmp_path: Path) -> None:
    session = tmp_path / "session_20260613_000000_pid1"
    session.mkdir()
    rows = [
        _event(1, "gui.file_actions.add_file_group", 100.0, 100.0, metadata={"path": "sample.xyz"}),
        _event(2, "gui.file_actions.display_molecule_from_tree", 40.0, 30.0),
        _event(3, "gui.file_actions.display_molecule_from_tree", 90.0, 20.0),
        _event(4, "other.top_level", 150.0, 10.0),
    ]
    _write_jsonl(session / "events.jsonl", rows)

    events = load_trace_events(session)
    stats, _children, findings = analyze_events(events)

    assert stats["gui.file_actions.add_file_group"].total_ms == 100.0
    assert stats["gui.file_actions.add_file_group"].exclusive_total_ms == 50.0
    assert stats["gui.file_actions.display_molecule_from_tree"].count == 2
    assert len(findings) == 1
    assert findings[0].path == "sample.xyz"
    assert findings[0].display_count == 2
    assert findings[0].total_display_ms == 50.0

    markdown = render_markdown(events, stats, findings, limit=5)
    assert "Duplicate file-display detection" in markdown
    assert "sample.xyz" in markdown
    assert "gui.file_actions.add_file_group" in markdown


def test_perf_trace_analyzer_reads_zip_and_writes_csv(tmp_path: Path) -> None:
    session = tmp_path / "session_20260613_000000_pid1"
    session.mkdir()
    _write_jsonl(
        session / "events.jsonl",
        [
            _event(1, "parent", 50.0, 50.0),
            _event(2, "child", 30.0, 10.0),
        ],
    )
    archive = tmp_path / "trace.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.write(session / "events.jsonl", arcname=f"{session.name}/events.jsonl")

    events = load_trace_events(archive)
    stats, _children, findings = analyze_events(events)
    assert findings == []
    assert stats["parent"].exclusive_total_ms == 40.0

    csv_path = tmp_path / "summary.csv"
    write_summary_csv(stats, csv_path)
    text = csv_path.read_text(encoding="utf-8")
    assert "exclusive_total_ms" in text
    assert "parent" in text
