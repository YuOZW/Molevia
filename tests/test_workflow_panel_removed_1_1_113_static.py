from __future__ import annotations

from pathlib import Path


def test_main_window_does_not_import_or_construct_workflow_bottom_panel() -> None:
    text = Path("molecule_editor/gui/main_window.py").read_text(encoding="utf-8")
    assert "WorkflowBottomPanel" not in text
    assert "workflow_bottom_panel =" not in text
    assert "addWidget(self.workflow_bottom_panel" not in text


def test_workflow_bottom_panel_sync_is_compatibility_noop() -> None:
    text = Path("molecule_editor/gui/main_window_workflow.py").read_text(encoding="utf-8")
    body = text.split("def _sync_workflow_bottom_panel", 1)[1]
    assert "update_for_context" not in body
    assert "return" in body


def test_tool_area_clear_does_not_call_set_parent_none() -> None:
    text = Path("molecule_editor/gui/calculation_browser/tool_area.py").read_text(encoding="utf-8")
    assert "widget.setParent(None)" not in text
