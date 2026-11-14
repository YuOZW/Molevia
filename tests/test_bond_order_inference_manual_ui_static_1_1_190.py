from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_manual_bond_order_action_source_wiring_1_1_190() -> None:
    actions = (ROOT / "molecule_editor" / "gui" / "main_window_actions.py").read_text(encoding="utf-8")
    menus = (ROOT / "molecule_editor" / "gui" / "main_window_menus.py").read_text(encoding="utf-8")
    tool_area = (ROOT / "molecule_editor" / "gui" / "calculation_browser" / "tool_area.py").read_text(encoding="utf-8")
    view_state = (ROOT / "molecule_editor" / "gui" / "main_window_view_state.py").read_text(encoding="utf-8")

    assert "self.infer_bond_orders_action = QtGui.QAction(\"結合次数を自動判定...\", self)" in actions
    assert "self.infer_bond_orders_action.triggered.connect(self.infer_bond_orders_current_molecule)" in actions
    assert "edit_menu.addAction(self.infer_bond_orders_action)" in menus
    assert "infer_bond_orders_action" in tool_area
    assert "self.infer_bond_orders_action" in view_state
