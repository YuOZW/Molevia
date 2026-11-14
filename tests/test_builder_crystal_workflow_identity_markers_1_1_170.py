from __future__ import annotations

from PySide6 import QtWidgets
import pytest

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.workflow import WorkflowState
from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _mol(name: str, *, path: str, source_format: str) -> Molecule:
    return Molecule(
        name=name,
        path=path,
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.96)],
        source_format=source_format,
    )


def _section(win, key: str):  # noqa: ANN001
    return win.tool_area_widget.findChild(QtWidgets.QWidget, f"toolSection_{key}")


def test_builder_marker_replaces_visible_identity_section_but_workflow_state_remains(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        win._add_molecule(_mol("editable", path="editable.xyz", source_format="xyz"), activate=True)
        qt_app.processEvents()

        marker = _section(win, "workflow.builder")
        assert win.current_workflow_state is WorkflowState.BUILDER
        assert marker is not None
        assert marker.property("molevia_tool_section_hidden_identity") is True
        assert marker.isHidden()
        assert not marker.findChildren(QtWidgets.QToolButton)
    finally:
        win.close()


def test_crystal_marker_replaces_visible_identity_section_but_workflow_state_remains(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        crystal = annotate_document_kind(_mol("crystal", path="crystal.cif", source_format="cif"), DocumentKind.CRYSTAL)
        win._add_molecule(crystal, activate=True)
        qt_app.processEvents()

        marker = _section(win, "workflow.crystal_viewer")
        assert win.current_workflow_state is WorkflowState.CRYSTAL_VIEWER
        assert marker is not None
        assert marker.property("molevia_tool_section_hidden_identity") is True
        assert marker.isHidden()
        assert not marker.findChildren(QtWidgets.QToolButton)
    finally:
        win.close()
