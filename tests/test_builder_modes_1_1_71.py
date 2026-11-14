from __future__ import annotations

from PySide6 import QtCore, QtGui
import pytest

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.builder_modes import BuilderMode
from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _mol(name: str, *, path: str = "water.xyz", source_format: str = "xyz", read_only: bool = False) -> Molecule:
    return Molecule(
        name=name,
        path=path,
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.96)],
        bonds=[Bond(0, 1, 1)],
        source_format=source_format,
        read_only=read_only,
    )


def test_builder_mode_enum_exposes_1_1_71_modes() -> None:
    assert BuilderMode.SELECT.value == "select"
    assert BuilderMode.ADD_ATOM.value == "add_atom"
    assert BuilderMode.REPLACE_ATOM.value == "replace_atom"
    assert BuilderMode.ADD_BOND.value == "add_bond"
    assert BuilderMode.CHANGE_BOND_ORDER.value == "change_bond_order"
    assert BuilderMode.ADD_FRAGMENT.value == "add_fragment"
    assert BuilderMode.EDIT_GEOMETRY.value == "edit_geometry"
    assert BuilderMode.DELETE.value == "delete"

    # Compatibility names used by the pre-1.1.71 controller remain valid.
    assert BuilderMode.CREATE_BOND is BuilderMode.ADD_BOND
    assert BuilderMode.DELETE_ATOM is BuilderMode.DELETE
    assert BuilderMode.normalize("bond") is BuilderMode.ADD_BOND
    assert BuilderMode.normalize("select") is BuilderMode.SELECT


def test_editable_builder_workflow_can_enter_builder_modes_and_updates_status(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        win._add_molecule(_mol("editable"), activate=True)
        qt_app.processEvents()

        assert win.current_builder_mode is BuilderMode.SELECT
        assert win.set_builder_mode(BuilderMode.ADD_ATOM)
        assert win.current_builder_mode is BuilderMode.ADD_ATOM
        assert "Builder mode: ADD_ATOM" in win.statusBar().currentMessage()
        assert win.property("builder_mode") == BuilderMode.ADD_ATOM.value
        assert win.cursor().shape() == QtCore.Qt.CursorShape.CrossCursor

        assert win.set_builder_mode(BuilderMode.ADD_BOND)
        assert win.current_builder_mode is BuilderMode.ADD_BOND
        assert "Builder mode: ADD_BOND" in win.statusBar().currentMessage()
    finally:
        win.close()


def test_read_only_result_cannot_enter_non_select_builder_mode(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        result = annotate_document_kind(
            _mol("calc", path="calc.log", source_format="gaussian_log", read_only=True),
            DocumentKind.CALCULATION,
        )
        win._add_molecule(result, activate=True)
        qt_app.processEvents()

        assert win.current_builder_mode is BuilderMode.SELECT
        assert not win.set_builder_mode(BuilderMode.ADD_ATOM)
        assert win.current_builder_mode is BuilderMode.SELECT
        assert "Builder mode: SELECT" in win.statusBar().currentMessage()
        assert win.property("builder_mode") == BuilderMode.SELECT.value
    finally:
        win.close()


def test_escape_returns_builder_mode_to_select(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        win._add_molecule(_mol("editable"), activate=True)
        qt_app.processEvents()
        assert win.set_builder_mode(BuilderMode.DELETE)
        assert win.current_builder_mode is BuilderMode.DELETE

        event = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_Escape, QtCore.Qt.KeyboardModifier.NoModifier)
        win.keyPressEvent(event)

        assert event.isAccepted()
        assert win.current_builder_mode is BuilderMode.SELECT
        assert "Builder mode: SELECT" in win.statusBar().currentMessage()
    finally:
        win.close()


def test_structure_builder_tool_actions_drive_explicit_builder_mode(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        win._add_molecule(_mol("editable"), activate=True)
        qt_app.processEvents()

        # Avoid opening the legacy StructureBuilderDialog in this unit-level check.
        win._set_build_mode(True)
        win._on_structure_builder_tool_requested("delete_atom")
        assert win.current_builder_mode is BuilderMode.DELETE
        assert win.builder_delete_atom_action.isChecked()

        win._on_structure_builder_tool_requested("")
        assert win.current_builder_mode is BuilderMode.ADD_FRAGMENT
    finally:
        win.close()
