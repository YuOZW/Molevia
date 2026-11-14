from __future__ import annotations

from PySide6 import QtWidgets
import pytest

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Molecule
from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _mol() -> Molecule:
    return Molecule(
        name="calc",
        path="calc.log",
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.96)],
        source_format="gaussian_log",
    )


def test_result_viewer_keeps_hidden_workflow_identity_marker_without_visible_header(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = annotate_document_kind(_mol(), DocumentKind.CALCULATION)
        win._add_molecule(mol, activate=True)
        qt_app.processEvents()

        marker = win.tool_area_widget.findChild(QtWidgets.QWidget, "toolSection_workflow.result_viewer")
        assert marker is not None
        assert marker.property("molevia_tool_section_marker") is True
        assert marker.isHidden()

        headers = [button.text() for button in win.tool_area_widget.findChildren(QtWidgets.QToolButton)]
        assert "Result viewer tools" not in headers
        assert "構造編集" not in headers
    finally:
        win.close()
