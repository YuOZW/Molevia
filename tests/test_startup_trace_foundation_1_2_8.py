from __future__ import annotations

import importlib.util
import os
from pathlib import Path


def _load_module(monkeypatch, *, enabled: bool):
    if enabled:
        monkeypatch.setenv("MOLEVIA_STARTUP_TRACE", "1")
    else:
        monkeypatch.delenv("MOLEVIA_STARTUP_TRACE", raising=False)
    path = Path("molecule_editor/core/startup_trace.py")
    spec = importlib.util.spec_from_file_location(f"startup_trace_test_{enabled}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_startup_trace_is_noop_when_disabled(monkeypatch) -> None:
    mod = _load_module(monkeypatch, enabled=False)
    token = mod.startup_timer()
    mod.startup_mark("ignored")
    mod.startup_duration("ignored", token)
    with mod.startup_span("ignored"):
        pass
    snapshot = mod.startup_trace_snapshot()
    assert snapshot["enabled"] is False
    assert snapshot["event_count"] == 0


def test_startup_trace_records_nested_spans_and_summary(monkeypatch) -> None:
    mod = _load_module(monkeypatch, enabled=True)
    with mod.startup_span("outer", item_count=2):
        with mod.startup_span("inner"):
            mod.startup_mark("ready", surface="test")
    snapshot = mod.startup_trace_snapshot()
    assert snapshot["enabled"] is True
    assert snapshot["event_count"] == 3
    spans = {event["name"]: event for event in snapshot["events"] if event["kind"] == "span"}
    assert spans["inner"]["parent"] == "outer"
    assert spans["inner"]["duration_seconds"] >= 0.0
    assert snapshot["span_summary"]["outer"]["count"] == 1
    assert snapshot["span_summary"]["inner"]["count"] == 1


def test_profile_source_contains_main_window_and_file_open_trace_points() -> None:
    main_window = Path("molecule_editor/gui/main_window.py").read_text(encoding="utf-8")
    file_loader = Path("molecule_editor/gui/file_loader.py").read_text(encoding="utf-8")
    molecule_io = Path("molecule_editor/core/molecule_io.py").read_text(encoding="utf-8")
    molecule_view = Path("molecule_editor/gui/molecule_view.py").read_text(encoding="utf-8")
    assert "main_window.vtk_view" in main_window
    assert "main_window.initial_tool_area" in main_window
    assert "file_loader.worker_path" in file_loader
    assert "molecule_io.xyz.parse" in molecule_io
    assert "molecule_view.refresh_scene" in molecule_view
