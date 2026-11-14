from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

PySide6 = pytest.importorskip("PySide6")
from PySide6 import QtWidgets


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


class _DummyOwner:
    def __init__(self, *, overlay: bool = False) -> None:
        self.overlay = overlay
        self.called: list[str] = []
        self.counts: list[tuple[str, str]] = []
        self.events: list[tuple[str, dict]] = []

    def _is_overlay_molecule(self, _mol):  # noqa: ANN001, ANN201
        return self.overlay

    def _tool_view_span(self, _name: str, **_metadata):  # noqa: ANN001, ANN202
        class _Span:
            def __enter__(self):
                return None

            def __exit__(self, exc_type, exc, tb):  # noqa: ANN001
                return False

        return _Span()

    def _tool_view_event(self, name: str, **metadata) -> None:  # noqa: ANN001
        self.events.append((name, dict(metadata)))

    def _tool_view_count(self, metric: str, amount: int = 1, **metadata) -> None:  # noqa: ANN001
        self.counts.append((metric, str(metadata.get("controller_key") or "")))

    def _add_crystal_viewer_workflow_sections(self, mol):  # noqa: ANN001, ANN201
        self.called.append("crystal_viewer")

    def _add_overlay_tool_sections(self, mol):  # noqa: ANN001, ANN201
        self.called.append("overlay")

    def _add_result_viewer_workflow_sections(self, mol, kind, item):  # noqa: ANN001, ANN201
        self.called.append(f"result_viewer:{kind}")

    def _add_input_setup_tool_sections(self, mol):  # noqa: ANN001, ANN201
        self.called.append("input_setup")

    def _add_trajectory_viewer_tool_sections(self, mol):  # noqa: ANN001, ANN201
        self.called.append("trajectory_viewer")

    def _add_builder_workflow_sections(self, mol):  # noqa: ANN001, ANN201
        self.called.append("builder")


def test_tool_area_controller_registry_dispatches_workflow_groups() -> None:
    _app()
    from molecule_editor.gui.calculation_browser.tool_area_controllers import ToolAreaBuildContext, dispatch_tool_area_sections, tool_area_controller_keys
    from molecule_editor.workflow import WorkflowState

    assert "builder" in tool_area_controller_keys()
    assert "result_viewer" in tool_area_controller_keys()

    mol = SimpleNamespace(metadata={})
    owner = _DummyOwner()
    key = dispatch_tool_area_sections(
        owner,
        ToolAreaBuildContext(item=QtWidgets.QTreeWidgetItem(["result"]), mol=mol, state=WorkflowState.RESULT_VIEWER, kind="gaussian_step"),
    )
    assert key == "result_viewer"
    assert owner.called == ["result_viewer:gaussian_step"]
    assert ("controller_dispatch", "result_viewer") in owner.counts
    assert any(name == "gui.tool_view.controller.dispatch" for name, _metadata in owner.events)

    overlay_owner = _DummyOwner(overlay=True)
    key = dispatch_tool_area_sections(
        overlay_owner,
        ToolAreaBuildContext(item=QtWidgets.QTreeWidgetItem(["overlay"]), mol=mol, state=WorkflowState.BUILDER, kind="overlay"),
    )
    assert key == "overlay"
    assert overlay_owner.called == ["overlay"]


def test_tool_area_update_uses_controller_dispatch_source_boundary() -> None:
    source = Path("molecule_editor/gui/calculation_browser/tool_area.py").read_text(encoding="utf-8")
    assert "from molecule_editor.gui.calculation_browser.tool_area_controllers import" in source
    assert "dispatch_tool_area_sections(" in source
    assert "ToolAreaBuildContext(" in source


def test_tool_view_acceptance_checker_reports_pass_and_fail(tmp_path: Path) -> None:
    from tools.check_tool_view_performance import evaluate_tool_view_trace, render_tool_view_acceptance_markdown

    events = tmp_path / "events.jsonl"
    rows = [
        {
            "schema_version": 1,
            "index": 1,
            "timestamp_iso": "2026-06-27T00:00:00+00:00",
            "kind": "span",
            "name": "gui.tool_view.build.total",
            "duration_ms": 25.0,
            "thread_id": "1",
            "thread_name": "MainThread",
            "metadata": {},
        },
        {
            "schema_version": 1,
            "index": 2,
            "timestamp_iso": "2026-06-27T00:00:01+00:00",
            "kind": "event",
            "name": "gui.tool_view.update.counters",
            "duration_ms": None,
            "thread_id": "1",
            "thread_name": "MainThread",
            "metadata": {
                "widget_created": 5,
                "combo_rebuild": 1,
                "signal_connect": 3,
                "build_signature_hit": False,
            },
        },
        {
            "schema_version": 1,
            "index": 3,
            "timestamp_iso": "2026-06-27T00:00:02+00:00",
            "kind": "event",
            "name": "gui.tool_view.update.counters",
            "duration_ms": None,
            "thread_id": "1",
            "thread_name": "MainThread",
            "metadata": {
                "widget_created": 0,
                "combo_rebuild": 0,
                "signal_connect": 0,
                "build_signature_hit": True,
            },
        },
    ]
    events.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

    result = evaluate_tool_view_trace(tmp_path, profile="loose")
    assert not result.failed
    assert result.metrics["update_count"] == 2.0
    assert result.metrics["widgets_per_update"] == 2.5

    report = render_tool_view_acceptance_markdown(result)
    assert "Molevia tool-view performance acceptance" in report
    assert "Widgets created per update" in report
