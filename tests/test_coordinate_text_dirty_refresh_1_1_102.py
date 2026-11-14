from __future__ import annotations

from types import SimpleNamespace

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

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
        self.view = SimpleNamespace(molecule=Molecule("m", "", [Atom("C", 1, 2, 3)]))
        self.tabs = _Tabs(1)
        self.tree = SimpleNamespace(currentItem=lambda: None)
        self.coordinate_editor = QtWidgets.QPlainTextEdit()
        self.summary_text = QtWidgets.QPlainTextEdit()
        self.calculation_text = QtWidgets.QPlainTextEdit()
        self.apply_coordinate_button = QtWidgets.QPushButton()
        self._coordinate_text_updating = False
        self._current_tree_summary = None
        self.updated_actions = 0

    def _document_capabilities(self, mol):  # noqa: ANN001, ANN201
        return SimpleNamespace(coordinate_text_editable=True)

    def _calculation_result_text_for_current_item(self) -> str:
        return ""

    def _apply_workspace_for_current_molecule(self) -> None:
        pass

    def _sync_workflow_bottom_panel(self) -> None:
        pass

    def _update_actions_enabled(self) -> None:
        self.updated_actions += 1


def test_mark_side_texts_dirty_invalidates_coordinate_cache(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    window.refresh_coordinate_text(force=False)
    first = window.coordinate_editor.toPlainText()
    assert "C" in first
    assert window._coordinate_text_dirty is False

    window.view.molecule.atoms[0].x = 9.0
    window._mark_side_texts_dirty(coordinate=True, summary=False, calculation=False)
    window.refresh_coordinate_text(force=False)
    second = window.coordinate_editor.toPlainText()
    assert second != first
    assert "9" in second
    assert window._coordinate_text_dirty is False
