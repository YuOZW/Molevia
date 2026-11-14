from __future__ import annotations

from types import SimpleNamespace

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from molecule_editor.core.coordinate_text import COORDINATE_TEXT_FORMATS
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.main_window_view_state import MainWindowViewStateMixin


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class _Tabs:
    def __init__(self, index: int = 1) -> None:
        self.index = index

    def currentIndex(self) -> int:
        return self.index


class _DummyWindow(MainWindowViewStateMixin):
    def __init__(self) -> None:
        self.view = SimpleNamespace(molecule=Molecule("water", "", [Atom("O", 0, 0, 0), Atom("H", 0, 0, 1)]))
        self.tabs = _Tabs(1)
        self.tree = SimpleNamespace(currentItem=lambda: None)
        self.coordinate_editor = QtWidgets.QPlainTextEdit()
        self.summary_text = QtWidgets.QPlainTextEdit()
        self.calculation_text = QtWidgets.QPlainTextEdit()
        self.apply_coordinate_button = QtWidgets.QPushButton()
        self.coordinate_format_combo = QtWidgets.QComboBox()
        for fmt in COORDINATE_TEXT_FORMATS:
            self.coordinate_format_combo.addItem(fmt.label, fmt.key)
        self._coordinate_text_updating = False
        self._current_tree_summary = None

    def _document_capabilities(self, mol):  # noqa: ANN001, ANN201
        return SimpleNamespace(coordinate_text_editable=True)

    def _calculation_result_text_for_current_item(self) -> str:
        return ""

    def _apply_workspace_for_current_molecule(self) -> None:
        pass

    def _sync_workflow_bottom_panel(self) -> None:
        pass

    def _update_actions_enabled(self) -> None:
        pass



def test_coordinate_tab_format_combo_changes_display_text(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    window.refresh_coordinate_text(force=False)
    assert window.coordinate_editor.toPlainText().splitlines()[0] == "2"

    idx = window.coordinate_format_combo.findData("pdb")
    assert idx >= 0
    window.coordinate_format_combo.setCurrentIndex(idx)
    window.on_coordinate_format_changed()

    text = window.coordinate_editor.toPlainText()
    assert text.startswith("HETATM")
    assert "END" in text
    assert window._coordinate_text_format_value() == "pdb"


def test_coordinate_format_is_part_of_coordinate_cache(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    window.refresh_coordinate_text(force=False)
    xyz_text = window.coordinate_editor.toPlainText()

    idx = window.coordinate_format_combo.findData("cif")
    window.coordinate_format_combo.setCurrentIndex(idx)
    window.on_coordinate_format_changed()
    cif_text = window.coordinate_editor.toPlainText()

    assert cif_text != xyz_text
    assert "_atom_site_Cartn_x" in cif_text
