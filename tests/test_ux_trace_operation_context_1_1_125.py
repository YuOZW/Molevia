from __future__ import annotations

import json
from pathlib import Path


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_ux_operation_context_enriches_slow_events_with_parent_operation(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))
    monkeypatch.setenv("MOLEVIA_PERF_SLOW_SPAN_MS", "10")

    with performance.ux_operation("open_file", path_count=1) as root:
        with performance.ux_operation("tree_navigation", item_title="step 10") as child:
            performance.perf_record_duration("gui.qt.notify", 25.0, receiver_class="QTreeWidget")

    paths = performance.perf_trace_paths()
    slow_rows = _read_jsonl(Path(paths["slow_events_jsonl"]))
    assert len(slow_rows) == 1
    metadata = slow_rows[0]["metadata"]
    assert metadata["operation_id"] == child.id
    assert metadata["operation_name"] == "tree_navigation"
    assert metadata["operation_parent_id"] == root.id
    assert metadata["operation_parent_name"] == "open_file"
    assert metadata["operation_root_name"] == "open_file"
    assert metadata["operation_depth"] == 1
    assert metadata["operation_stack"] == ["open_file", "tree_navigation"]

    event_rows = _read_jsonl(Path(paths["events_jsonl"]))
    assert any(row["name"] == "ux.operation.start" and row["metadata"]["operation_name"] == "open_file" for row in event_rows)
    assert any(row["name"] == "ux.operation.end" and row["metadata"]["operation_name"] == "tree_navigation" for row in event_rows)

    performance.reset_perf_trace_for_tests()


def test_known_hot_path_span_starts_auto_operation_for_children(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))
    monkeypatch.setenv("MOLEVIA_PERF_SLOW_SPAN_MS", "1")

    with performance.perf_span("gui.file_actions.display_molecule_from_tree", atom_count=3):
        performance.perf_record_duration("gui.molecule_view.set_molecule", 5.0)

    paths = performance.perf_trace_paths()
    rows = _read_jsonl(Path(paths["events_jsonl"]))
    set_molecule = next(row for row in rows if row["name"] == "gui.molecule_view.set_molecule")
    assert set_molecule["metadata"]["operation_name"] == "tree_navigation"
    assert set_molecule["metadata"]["operation_root_name"] == "tree_navigation"
    assert set_molecule["metadata"]["operation_stack"] == ["tree_navigation"]

    display_span = next(row for row in rows if row["name"] == "gui.file_actions.display_molecule_from_tree")
    assert display_span["metadata"]["operation_name"] == "tree_navigation"

    performance.reset_perf_trace_for_tests()


def test_qt_notify_uses_operation_context_source() -> None:
    source = (Path(__file__).resolve().parents[1] / "molecule_editor" / "gui" / "error_reporter.py").read_text(encoding="utf-8")
    assert "with ux_operation(" in source
    assert "perf_record_duration(\"gui.qt.notify\"" in source
    assert "operation_name = _qt_operation_name(receiver, event)" in source
