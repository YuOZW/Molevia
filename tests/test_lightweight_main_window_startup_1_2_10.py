from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_main_window_source_defers_measurement_tabs_and_tool_area() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "main_window.py").read_text(encoding="utf-8")
    before_class = source.split("class MainWindow", 1)[0]
    assert "from molecule_editor.gui.measurement_panel import MeasurementPanel" not in before_class
    assert "self.measurement_panel = None" in source
    assert "def _ensure_measurement_panel" in source
    assert "def _ensure_side_tab_content" in source
    assert "self.coordinate_editor = None" in source
    assert "self.summary_text = None" in source
    assert "self.calculation_text = None" in source
    assert "def _schedule_first_show_deferred_ui" in source
    assert "main_window.first_show_complete" in source


def test_icon_registry_has_cache_and_deferred_menu_api() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "icon_registry.py").read_text(encoding="utf-8")
    assert "_ICON_PATH_CACHE" in source
    assert "_ICON_CACHE" in source
    assert "def clear_icon_cache" in source
    assert "def prepare_main_window_action_icon_metadata" in source
    assert "def apply_toolbar_icons_to_main_window_actions" in source
    assert "def install_deferred_main_window_menu_icons" in source


def test_empty_window_builds_only_toolbar_icons_and_lazy_content() -> None:
    if importlib.util.find_spec("PySide6") is None:
        pytest.skip("PySide6 is required")
    code = r'''
import os
import sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
from PySide6 import QtWidgets
from molecule_editor.gui.main_window import MainWindow
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
window = MainWindow()
try:
    assert window.measurement_panel is None
    assert "molecule_editor.gui.measurement_panel" not in sys.modules
    assert window.coordinate_editor is None
    assert window.summary_text is None
    assert window.calculation_text is None
    assert window.tabs.count() == 4
    assert not window.open_action.icon().isNull()
    assert window.about_action.icon().isNull()
    window.show()
    app.processEvents()
    assert window._first_show_deferred_ui_scheduled is True
    assert window._initial_tool_area_requested is True
    window.tabs.setCurrentIndex(2)
    app.processEvents()
    assert window.summary_text is not None
    assert window.coordinate_editor is None
    assert window.calculation_text is None
    window._ensure_measurement_panel()
    assert window.measurement_panel is not None
    first = window.measurement_panel
    window._ensure_measurement_panel()
    assert window.measurement_panel is first
finally:
    window.close()
    app.processEvents()
'''
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_menu_icon_is_applied_on_first_menu_show() -> None:
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")

    from PySide6 import QtWidgets
    from molecule_editor.gui.main_window import MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = MainWindow()
    try:
        assert window.about_action.icon().isNull()
        menu = next(menu for menu in window.menuBar().findChildren(QtWidgets.QMenu) if window.about_action in menu.actions())
        menu.aboutToShow.emit()
        assert not window.about_action.icon().isNull()
    finally:
        window.close()
        app.processEvents()
