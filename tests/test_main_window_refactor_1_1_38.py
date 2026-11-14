from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_main_window_action_and_menu_helpers_are_split() -> None:
    main_window = (ROOT / "molecule_editor" / "gui" / "main_window.py").read_text(encoding="utf-8")
    actions = (ROOT / "molecule_editor" / "gui" / "main_window_actions.py").read_text(encoding="utf-8")
    menus = (ROOT / "molecule_editor" / "gui" / "main_window_menus.py").read_text(encoding="utf-8")

    assert "from molecule_editor.gui.main_window_actions import create_main_window_actions" in main_window
    assert "from molecule_editor.gui.main_window_menus import create_main_window_menus" in main_window
    assert "def create_main_window_actions(self) -> None:" in actions
    assert "def create_main_window_menus(self) -> None:" in menus


def test_main_window_keeps_lightweight_create_wrappers() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "main_window.py").read_text(encoding="utf-8")

    assert "def _create_actions(self) -> None:\n        create_main_window_actions(self)" in source
    assert "def _create_menus(self) -> None:\n        create_main_window_menus(self)" in source
    assert "self.new_action = QtGui.QAction" not in source
    assert "file_menu = self.menuBar().addMenu" not in source
