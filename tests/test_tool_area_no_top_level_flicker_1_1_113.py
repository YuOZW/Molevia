from __future__ import annotations

import pytest

from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=False, disable_vtk_render=True)


def test_clear_tool_area_does_not_reparent_widgets_to_none(qt_app) -> None:
    from PySide6 import QtWidgets

    from molecule_editor.gui.calculation_browser.tool_area import CalculationBrowserToolAreaMixin

    class Window(QtWidgets.QWidget, CalculationBrowserToolAreaMixin):
        def __init__(self) -> None:
            super().__init__()
            self.tool_area_layout = QtWidgets.QVBoxLayout(self)

    win = Window()
    child = QtWidgets.QLabel("transient", win)
    win.tool_area_layout.addWidget(child)
    try:
        win._clear_tool_area()
        qt_app.processEvents()
        assert child.parent() is win
        assert child.isHidden()
        assert not child.isWindow()
    finally:
        win.close()


def test_clear_tool_area_source_has_no_set_parent_none() -> None:
    from pathlib import Path

    text = Path("molecule_editor/gui/calculation_browser/tool_area.py").read_text(encoding="utf-8")
    assert "setParent(None)" not in text.replace("Do not call setParent(None) here", "")
