from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtTest, QtWidgets

from molecule_editor.gui.main_window import MainWindow
from tests.qt_test_utils import make_qt_app


ROOT = Path(__file__).resolve().parents[2]


def test_selecting_gaussian_frequency_preview_updates_summary_panel() -> None:
    app = make_qt_app(require_vtk=False, disable_vtk_render=True)
    win = MainWindow()
    try:
        win.show()
        app.processEvents()
        path = ROOT / "tests" / "fixtures" / "gaussian" / "frequency_water.log"
        win.open_paths([str(path)], asynchronous=False)
        root = win.tree.topLevelItem(0)
        mode_item = root.child(0).child(1)
        win.tabs.setCurrentIndex(2)
        app.processEvents()

        win.tree.scrollToItem(mode_item)
        app.processEvents()
        rect = win.tree.visualItemRect(mode_item)
        QtTest.QTest.mouseClick(
            win.tree.viewport(),
            QtCore.Qt.MouseButton.LeftButton,
            pos=rect.center(),
        )
        app.processEvents()

        assert win.tree.currentItem() is mode_item
        assert "Frequency: 1595.0000 cm^-1" in win.summary_text.toPlainText()
        assert "IR intensity: 44.0000" in win.summary_text.toPlainText()
    finally:
        win.close()
        app.processEvents()
