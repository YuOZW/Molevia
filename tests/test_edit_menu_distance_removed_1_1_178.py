from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_edit_menu_removes_bond_length_action_but_keeps_geometry_actions_in_source() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "main_window_menus.py").read_text(encoding="utf-8")
    edit_block = source.split('edit_menu = self.menuBar().addMenu("編集")', 1)[1].split('view_menu = self.menuBar().addMenu("表示")', 1)[0]
    assert "edit_menu.addAction(self.change_bond_action)" in edit_block
    assert "edit_menu.addAction(self.change_distance_action)" not in edit_block
    assert "edit_menu.addAction(self.change_angle_action)" in edit_block
    assert "edit_menu.addAction(self.change_dihedral_action)" in edit_block
