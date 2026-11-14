from __future__ import annotations

from pathlib import Path

import pytest

from tests.qt_test_utils import make_qt_app

ROOT = Path(__file__).resolve().parents[1]
TOOL_AREA = ROOT / "molecule_editor" / "gui" / "calculation_browser" / "tool_area.py"


def _tool_area_source() -> str:
    return TOOL_AREA.read_text(encoding="utf-8")


def test_tool_area_rebuild_no_longer_retires_or_delete_laters_widgets() -> None:
    text = _tool_area_source()
    assert "retired_" not in text
    assert "deleteLater()" not in text
    assert "_tool_area_pages" in text
    assert "_activate_tool_area_page" in text


def test_update_tool_area_activates_reusable_page_instead_of_clear_delete_rebuild() -> None:
    text = _tool_area_source()
    start = text.index("    def _update_tool_area")
    end = text.index("    def _crystal_overlay_tool_values", start)
    body = text[start:end]
    assert "_clear_tool_area()" not in body
    assert "_prepare_tool_area_page" in body
    assert "workflow_state_for_molecule(mol)" in body


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=False, disable_vtk_render=True)


def test_tool_area_pages_are_reused_without_retired_children(qt_app) -> None:
    from PySide6 import QtWidgets

    from molecule_editor.gui.calculation_browser.tool_area import CalculationBrowserToolAreaMixin
    from molecule_editor.workflow import WorkflowState

    class Window(QtWidgets.QWidget, CalculationBrowserToolAreaMixin):
        def __init__(self) -> None:
            super().__init__()
            self.tool_area_widget = QtWidgets.QWidget(self)
            self.tool_area_layout = QtWidgets.QVBoxLayout(self.tool_area_widget)

    win = Window()
    try:
        win._activate_tool_area_page(WorkflowState.BUILDER)
        builder_page = win._tool_workflow_container
        builder_page.layout().addWidget(QtWidgets.QLabel("builder child", builder_page))
        assert builder_page.objectName() == "workflow_tools_container"
        assert builder_page.property("workflow_state") == WorkflowState.BUILDER.value

        win._activate_tool_area_page(WorkflowState.RESULT_VIEWER)
        result_page = win._tool_workflow_container
        assert result_page is not builder_page
        assert result_page.parent() is win.tool_area_widget
        assert builder_page.parent() is win._tool_area_cache_host
        assert win.tool_area_widget.findChild(QtWidgets.QWidget, "workflow_tools_container") is result_page

        win._activate_tool_area_page(WorkflowState.BUILDER)
        assert win._tool_workflow_container is builder_page
        assert builder_page.parent() is win.tool_area_widget
        object_names = [w.objectName() for w in win.findChildren(QtWidgets.QWidget) if w.objectName()]
        assert not any(name.startswith("retired_") for name in object_names)
    finally:
        win.close()
