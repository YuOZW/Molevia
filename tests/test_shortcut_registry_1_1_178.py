from __future__ import annotations


def test_shortcut_registry_reassigns_ctrl_a_b_d_without_conflicts() -> None:
    from molecule_editor.core.shortcut_registry import default_shortcuts, effective_shortcuts, find_shortcut_conflicts

    shortcuts = effective_shortcuts()
    assert shortcuts["edit.change_bond"] == "Ctrl+B"
    assert shortcuts["edit.change_angle"] == "Ctrl+A"
    assert shortcuts["edit.change_dihedral"] == "Ctrl+D"
    assert shortcuts["edit.select_all"] == ""
    assert shortcuts["tools.builder"] == ""
    assert not find_shortcut_conflicts()

    definitions = default_shortcuts()
    assert definitions["edit.change_bond"].label == "Change bond"
    assert definitions["edit.change_angle"].label == "Change bond angle"
    assert definitions["edit.change_dihedral"].label == "Change dihedral angle"
