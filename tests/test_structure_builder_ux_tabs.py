from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

import os


def _prepare_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
    from PySide6 import QtWidgets

    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _double_click_event():
    from PySide6 import QtCore, QtGui

    local = QtCore.QPointF(4.0, 4.0)
    global_pos = QtCore.QPointF(4.0, 4.0)
    try:
        device = QtGui.QPointingDevice.primaryPointingDevice()
        return QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonDblClick,
            local,
            local,
            global_pos,
            QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.KeyboardModifier.NoModifier,
            device,
        )
    except TypeError:  # pragma: no cover - compatibility with older PySide6
        return QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonDblClick,
            local,
            QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.KeyboardModifier.NoModifier,
        )


def test_periodic_geometry_selector_double_click_activates_block() -> None:
    app = _prepare_qt()
    from molecule_editor.gui.structure_builder import PeriodicGeometrySelector

    selector = PeriodicGeometrySelector()
    activated = []
    selector.blockActivated.connect(lambda block: activated.append(block))
    try:
        assert selector._geometry_buttons
        button = selector._geometry_buttons[-1]
        expected = selector._geometry_button_blocks[id(button)][0]

        handled = selector.eventFilter(button, _double_click_event())

        assert handled
        assert activated == [expected]
        assert selector.selected_block() is expected
    finally:
        selector.close()
        app.processEvents()


def test_functional_group_selector_double_click_activates_block() -> None:
    app = _prepare_qt()
    from molecule_editor.gui.structure_builder import FunctionalGroupSelector

    selector = FunctionalGroupSelector()
    activated = []
    selector.blockActivated.connect(lambda block: activated.append(block))
    try:
        assert selector._group_buttons
        button = selector._group_buttons[-1]
        expected = selector._group_button_blocks[id(button)][0]

        handled = selector.eventFilter(button, _double_click_event())

        assert handled
        assert activated == [expected]
        assert selector.selected_block() is expected
    finally:
        selector.close()
        app.processEvents()


def test_structure_builder_is_wide_and_uses_tabs_for_block_sources() -> None:
    app = _prepare_qt()
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    dialog = StructureBuilderDialog()
    try:
        assert dialog.size().width() >= 700
        labels = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
        assert labels == ["ビルディングブロック", "周期表", "官能基"]
        assert dialog.tabs.currentWidget() is dialog.building_block_tab
    finally:
        dialog.close()
        app.processEvents()


def test_periodic_tab_ok_moves_back_to_building_block_tab() -> None:
    app = _prepare_qt()
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    dialog = StructureBuilderDialog()
    try:
        dialog.tabs.setCurrentWidget(dialog.periodic_selector)
        button = dialog.periodic_selector._geometry_buttons[-1]
        expected = dialog.periodic_selector._geometry_button_blocks[id(button)][0]
        dialog.periodic_selector._select_geometry_block(expected, button)

        dialog.periodic_selector.activate_selected_block()

        assert dialog.current_block is expected
        assert dialog.tabs.currentWidget() is dialog.building_block_tab
    finally:
        dialog.close()
        app.processEvents()


def test_functional_group_tab_double_click_moves_back_to_building_block_tab() -> None:
    app = _prepare_qt()
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    dialog = StructureBuilderDialog()
    try:
        dialog.tabs.setCurrentWidget(dialog.functional_group_selector)
        button = dialog.functional_group_selector._group_buttons[-1]
        expected = dialog.functional_group_selector._group_button_blocks[id(button)][0]

        handled = dialog.functional_group_selector.eventFilter(button, _double_click_event())

        assert handled
        assert dialog.current_block is expected
        assert dialog.tabs.currentWidget() is dialog.building_block_tab
    finally:
        dialog.close()
        app.processEvents()


def test_periodic_tab_selection_applies_without_ok_and_stays_on_tab() -> None:
    app = _prepare_qt()
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    dialog = StructureBuilderDialog()
    try:
        dialog.tabs.setCurrentWidget(dialog.periodic_selector)
        button = dialog.periodic_selector._geometry_buttons[-1]
        expected = dialog.periodic_selector._geometry_button_blocks[id(button)][0]

        dialog.periodic_selector._select_geometry_block(expected, button)

        assert dialog.current_block is expected
        assert dialog.selected_block() is expected
        assert dialog.tabs.currentWidget() is dialog.periodic_selector

        dialog.tabs.setCurrentWidget(dialog.building_block_tab)
        assert dialog.current_block is expected
        assert dialog.preview_view.molecule is not None
        assert dialog.preview_view.molecule.name == expected.name
    finally:
        dialog.close()
        app.processEvents()



def test_periodic_geometry_icon_click_moves_to_building_block_tab() -> None:
    app = _prepare_qt()
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    dialog = StructureBuilderDialog()
    try:
        dialog.tabs.setCurrentWidget(dialog.periodic_selector)
        button = dialog.periodic_selector._geometry_buttons[-1]
        expected = dialog.periodic_selector._geometry_button_blocks[id(button)][0]

        button.click()
        app.processEvents()

        assert dialog.current_block is expected
        assert dialog.tabs.currentWidget() is dialog.building_block_tab
    finally:
        dialog.close()
        app.processEvents()


def test_functional_group_icon_click_moves_to_building_block_tab() -> None:
    app = _prepare_qt()
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    dialog = StructureBuilderDialog()
    try:
        dialog.tabs.setCurrentWidget(dialog.functional_group_selector)
        button = dialog.functional_group_selector._group_buttons[-1]
        expected = dialog.functional_group_selector._group_button_blocks[id(button)][0]

        button.click()
        app.processEvents()

        assert dialog.current_block is expected
        assert dialog.tabs.currentWidget() is dialog.building_block_tab
    finally:
        dialog.close()
        app.processEvents()


def test_builder_candidate_icon_sizes_use_requested_scales() -> None:
    app = _prepare_qt()
    from PySide6 import QtCore
    from molecule_editor.gui.structure_builder import FunctionalGroupSelector, PeriodicGeometrySelector

    periodic = PeriodicGeometrySelector()
    functional = FunctionalGroupSelector()
    try:
        assert periodic._geometry_buttons[0].iconSize() == QtCore.QSize(106, 71)
        assert functional._group_buttons[0].iconSize() == QtCore.QSize(176, 118)
    finally:
        periodic.close()
        functional.close()
        app.processEvents()


def test_builder_preview_marks_and_reassigns_the_leaving_hydrogen() -> None:
    app = _prepare_qt()
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    dialog = StructureBuilderDialog()
    try:
        methyl = next(block for block in dialog.functional_blocks if block.block_id == "methyl")
        dialog._set_current_block(methyl, switch_to_block_tab=True)
        assert dialog.selected_leaving_hydrogen() == methyl.leaving_hydrogen_index
        assert dialog.preview_view.secondary_selected_atoms == [methyl.leaving_hydrogen_index]
        assert dialog.status_label.isHidden()
        assert dialog.status_label.text() == ""

        alternate_h = next(
            idx for idx, atom in enumerate(methyl.atoms)
            if atom.symbol == "H" and idx != methyl.leaving_hydrogen_index
        )
        assert dialog._handle_preview_atom_click(alternate_h) is True
        assert dialog.pending_leaving_hydrogen_index == alternate_h
        assert dialog.selected_atom() == alternate_h
        assert dialog.preview_view.selected_atoms == [alternate_h]
        assert dialog.preview_view.secondary_selected_atoms == []

        assert dialog._handle_preview_atom_click(methyl.central_atom_index) is True
        assert dialog.pending_leaving_hydrogen_index is None
        assert dialog.selected_atom() == methyl.central_atom_index
        assert dialog.selected_leaving_hydrogen() == alternate_h
    finally:
        dialog.close()
        app.processEvents()

def _ctrl_z_event(event_type=None):
    from PySide6 import QtCore, QtGui

    return QtGui.QKeyEvent(
        event_type or QtCore.QEvent.Type.KeyPress,
        QtCore.Qt.Key.Key_Z,
        QtCore.Qt.KeyboardModifier.ControlModifier,
    )


def _ctrl_y_event(event_type=None):
    from PySide6 import QtCore, QtGui

    return QtGui.QKeyEvent(
        event_type or QtCore.QEvent.Type.KeyPress,
        QtCore.Qt.Key.Key_Y,
        QtCore.Qt.KeyboardModifier.ControlModifier,
    )


def test_structure_builder_forwards_undo_from_preview_child() -> None:
    app = _prepare_qt()
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    dialog = StructureBuilderDialog()
    undo_events = []
    dialog.undoRequested.connect(lambda: undo_events.append("undo"))
    try:
        dialog.show()
        app.processEvents()

        event = _ctrl_z_event()
        assert dialog.eventFilter(dialog.preview_view, event) is True

        assert undo_events == ["undo"]
        assert event.isAccepted()
    finally:
        dialog.close()
        app.processEvents()


def test_structure_builder_accepts_shortcut_override_but_waits_for_keypress() -> None:
    app = _prepare_qt()
    from PySide6 import QtCore
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    dialog = StructureBuilderDialog()
    undo_events = []
    dialog.undoRequested.connect(lambda: undo_events.append("undo"))
    try:
        dialog.show()
        app.processEvents()

        event = _ctrl_z_event(QtCore.QEvent.Type.ShortcutOverride)
        assert dialog.eventFilter(dialog.preview_view, event) is False

        assert undo_events == []
        assert event.isAccepted()
    finally:
        dialog.close()
        app.processEvents()


def test_structure_builder_does_not_steal_text_widget_undo() -> None:
    app = _prepare_qt()
    from PySide6 import QtWidgets
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    dialog = StructureBuilderDialog()
    undo_events = []
    dialog.undoRequested.connect(lambda: undo_events.append("undo"))
    line_edit = QtWidgets.QLineEdit(dialog)
    try:
        dialog.show()
        line_edit.show()
        line_edit.setFocus()
        app.processEvents()

        event = _ctrl_z_event()
        assert dialog.eventFilter(line_edit, event) is False

        assert undo_events == []
    finally:
        dialog.close()
        app.processEvents()


def test_structure_builder_forwards_redo_from_preview_child() -> None:
    app = _prepare_qt()
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    dialog = StructureBuilderDialog()
    redo_events = []
    dialog.redoRequested.connect(lambda: redo_events.append("redo"))
    try:
        dialog.show()
        app.processEvents()

        event = _ctrl_y_event()
        assert dialog.eventFilter(dialog.preview_view, event) is True

        assert redo_events == ["redo"]
        assert event.isAccepted()
    finally:
        dialog.close()
        app.processEvents()
