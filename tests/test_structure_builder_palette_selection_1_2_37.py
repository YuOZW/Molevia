from __future__ import annotations

from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "molecule_editor" / "gui" / "structure_builder.py"


def test_builder_source_centralizes_selector_checks_on_current_preview_block() -> None:
    source = SOURCE.read_text(encoding="utf-8")

    assert "def sync_displayed_block(" in source
    assert "def _sync_selector_selection_to_current_block(" in source
    assert "self.periodic_selector.sync_displayed_block(self.current_block)" in source
    assert "self.functional_group_selector.sync_displayed_block(self.current_block)" in source
    assert "self.tabs.currentChanged.connect(self._on_builder_tab_changed)" in source


def test_only_the_previewed_block_is_checked_across_source_tabs() -> None:
    pytest.importorskip("PySide6")
    pytest.importorskip("vtkmodules")
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")

    from PySide6 import QtWidgets
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    saved_state = (
        StructureBuilderDialog._session_initialized,
        StructureBuilderDialog._session_block_source,
        StructureBuilderDialog._session_block_id,
        StructureBuilderDialog._session_selected_atom_index,
        StructureBuilderDialog._session_leaving_hydrogen_index,
        StructureBuilderDialog._session_pending_leaving_hydrogen_index,
        StructureBuilderDialog._session_active_tool,
        StructureBuilderDialog._session_builder_state,
    )
    StructureBuilderDialog._session_initialized = False
    StructureBuilderDialog._session_block_source = None
    StructureBuilderDialog._session_block_id = None
    StructureBuilderDialog._session_selected_atom_index = 0
    StructureBuilderDialog._session_leaving_hydrogen_index = None
    StructureBuilderDialog._session_pending_leaving_hydrogen_index = None
    StructureBuilderDialog._session_active_tool = None
    StructureBuilderDialog._session_builder_state = None

    dialog = StructureBuilderDialog()
    try:
        dialog._sync_selector_selection_to_current_block()

        current = dialog.current_block
        checked_functional = [
            block
            for block, button in dialog.functional_group_selector._group_button_blocks.values()
            if button.isChecked()
        ]
        checked_periodic = [
            block
            for block, button in dialog.periodic_selector._geometry_button_blocks.values()
            if button.isChecked()
        ]
        assert current.source == "functional_groups"
        assert [block.block_id for block in checked_functional] == [current.block_id]
        assert checked_periodic == []

        periodic_block = next(iter(dialog.periodic_selector._geometry_button_blocks.values()))[0]
        dialog._set_current_block(periodic_block, switch_to_block_tab=False)
        checked_functional = [
            block
            for block, button in dialog.functional_group_selector._group_button_blocks.values()
            if button.isChecked()
        ]
        checked_periodic = [
            block
            for block, button in dialog.periodic_selector._geometry_button_blocks.values()
            if button.isChecked()
        ]
        assert checked_functional == []
        assert [block.block_id for block in checked_periodic] == [periodic_block.block_id]

        stale_functional_button = next(iter(dialog.functional_group_selector._group_button_blocks.values()))[1]
        stale_functional_button.setChecked(True)
        dialog.open_functional_groups()
        app.processEvents()
        assert not any(button.isChecked() for button in dialog.functional_group_selector._group_buttons)
    finally:
        dialog.close()
        app.processEvents()
        (
            StructureBuilderDialog._session_initialized,
            StructureBuilderDialog._session_block_source,
            StructureBuilderDialog._session_block_id,
            StructureBuilderDialog._session_selected_atom_index,
            StructureBuilderDialog._session_leaving_hydrogen_index,
            StructureBuilderDialog._session_pending_leaving_hydrogen_index,
            StructureBuilderDialog._session_active_tool,
            StructureBuilderDialog._session_builder_state,
        ) = saved_state
