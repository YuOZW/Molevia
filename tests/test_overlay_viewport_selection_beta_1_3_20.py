from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_manual_overlay_dialog_is_modeless_and_captures_viewport_selection_order() -> None:
    dialog = (ROOT / "molecule_editor" / "gui" / "overlay_correspondence_dialog.py").read_text(encoding="utf-8")
    actions = (ROOT / "molecule_editor" / "gui" / "main_window_overlay_actions.py").read_text(encoding="utf-8")

    assert "self.setModal(False)" in dialog
    assert "現在の選択を参照原子として取り込む" in dialog
    assert "現在の選択を移動原子として取り込む" in dialog
    assert "self.reference_atoms = list(self._current_selection())" in dialog
    assert "self.mobile_atoms = list(self._current_selection())" in dialog
    assert '["#", "参照", "元素", "移動", "元素"]' in dialog
    assert "_move_selected_row" in dialog
    assert "_delete_selected_row" in dialog
    assert "_clear_pairs" in dialog
    assert "dlg.show()" in actions
    assert "dlg.exec()" not in actions[actions.index("def show_manual_overlay_dialog"):actions.index("def show_overlay_manager_dialog")]


def test_manual_overlay_cancel_restores_original_molecule_camera_and_selection() -> None:
    actions = (ROOT / "molecule_editor" / "gui" / "main_window_overlay_actions.py").read_text(encoding="utf-8")
    block = actions[actions.index("def show_manual_overlay_dialog"):actions.index("def show_overlay_manager_dialog")]
    assert "original_molecule = ref" in block
    assert "original_selection = list" in block
    assert "original_camera = self.view.camera_state()" in block
    assert "restore_original_view" in block
    assert "self.view.restore_camera_state(original_camera" in block
    assert "self.view._set_selected_atoms(original_selection" in block


def test_manual_and_viewport_paths_share_same_core_overlay_api() -> None:
    actions = (ROOT / "molecule_editor" / "gui" / "main_window_overlay_actions.py").read_text(encoding="utf-8")
    dialog = (ROOT / "molecule_editor" / "gui" / "overlay_correspondence_dialog.py").read_text(encoding="utf-8")
    assert "parse_correspondence_text" in dialog
    assert "create_overlay_molecule(" in actions
    assert "manual_pair=(ref_ids, mob_ids)" in actions
