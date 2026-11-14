from __future__ import annotations

import json
from pathlib import Path


def test_perf_trace_is_disabled_by_default(monkeypatch) -> None:
    from molecule_editor.core import performance

    performance.reset_perf_trace_for_tests()
    monkeypatch.delenv("MOLEVIA_PERF_TRACE", raising=False)
    monkeypatch.delenv("MOLEVIA_PERF_TRACE_DIR", raising=False)

    with performance.perf_span("disabled.span", value=1):
        pass

    assert performance.perf_trace_paths() == {}
    performance.reset_perf_trace_for_tests()


def test_perf_trace_writes_jsonl_csv_and_summary(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_PERF_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    with performance.perf_span("unit.test.span", path=tmp_path / "sample.xyz", atom_count=3):
        sum(range(10))
    performance.perf_event("unit.test.event", detail={"ok": True})
    summary = performance.flush_perf_summary()
    paths = performance.perf_trace_paths()

    root = Path(paths["root"])
    assert root.is_dir()
    assert root.parent == tmp_path
    assert Path(paths["events_jsonl"]).is_file()
    assert Path(paths["events_csv"]).is_file()
    assert Path(paths["summary_json"]).is_file()
    assert Path(paths["metadata_json"]).is_file()

    jsonl_lines = Path(paths["events_jsonl"]).read_text(encoding="utf-8").splitlines()
    assert len(jsonl_lines) == 2
    first = json.loads(jsonl_lines[0])
    assert first["name"] == "unit.test.span"
    assert first["kind"] == "span"
    assert first["duration_ms"] >= 0.0
    assert first["metadata"]["path"].endswith("sample.xyz")

    assert summary["spans"]["unit.test.span"]["count"] == 1
    persisted = json.loads(Path(paths["summary_json"]).read_text(encoding="utf-8"))
    assert persisted["event_count"] == 2
    assert persisted["spans"]["unit.test.span"]["max_ms"] >= 0.0

    performance.reset_perf_trace_for_tests()
