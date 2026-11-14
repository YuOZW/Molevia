from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

import os


def _prepare_window():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
    os.environ.setdefault("MOLEVIA_DISABLE_SPLASH", "1")
    from PySide6 import QtWidgets
    from molecule_editor.gui.main_window import MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = MainWindow()
    return app, window


def test_builder_edit_tool_actions_are_between_build_mode_and_quick_clean() -> None:
    app, window = _prepare_window()
    try:
        from PySide6 import QtWidgets

        main_toolbar = next(tb for tb in window.findChildren(QtWidgets.QToolBar) if tb.windowTitle() == "メイン")
        actions = main_toolbar.actions()
        names = [action.objectName() or action.text() for action in actions]
        ordered = [
            window.build_mode_action,
            window.builder_delete_atom_action,
            window.builder_valence_up_action,
            window.builder_valence_down_action,
            window.quick_clean_action,
        ]
        indices = [actions.index(action) for action in ordered]
        assert indices == sorted(indices)
        assert indices == list(range(indices[0], indices[0] + len(indices)))
        assert names[indices[1]] == "原子削除"
        assert names[indices[2]] == "価数アップ"
        assert names[indices[3]] == "価数ダウン"
    finally:
        window.close()
        app.processEvents()


def test_builder_toolbar_actions_have_icons_and_toggle_with_dialog_tool() -> None:
    app, window = _prepare_window()
    try:
        for action in (
            window.builder_delete_atom_action,
            window.builder_valence_up_action,
            window.builder_valence_down_action,
        ):
            assert action.isCheckable()
            assert not action.icon().isNull()

        # Avoid loading the full builder dialog here: the sync helper should still
        # reflect externally reported StructureBuilder tool state on the toolbar.
        window._build_mode_enabled = True
        window._structure_builder_active_tool = "add_hydrogen"
        window._sync_builder_tool_actions()
        assert window.builder_valence_up_action.isChecked()
        assert not window.builder_delete_atom_action.isChecked()
        assert not window.builder_valence_down_action.isChecked()
    finally:
        window.close()
        app.processEvents()
