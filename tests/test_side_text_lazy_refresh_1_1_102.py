from __future__ import annotations

from types import SimpleNamespace

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui import main_window_view_state as view_state_module
from molecule_editor.gui.main_window_view_state import MainWindowViewStateMixin


@pytest.fixture(scope="module")
def qapp():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    return app


class _Tabs:
    def __init__(self, index: int = 0) -> None:
        self.index = index

    def currentIndex(self) -> int:
        return self.index


class _Tree:
    def currentItem(self):  # noqa: ANN201
        return None


class _DummyWindow(MainWindowViewStateMixin):
    def __init__(self) -> None:
        self.view = SimpleNamespace(
            molecule=Molecule("water", "", [Atom("O", 0, 0, 0), Atom("H", 0, 0, 1)]),
        )
        self.tabs = _Tabs(0)
        self.tree = _Tree()
        self.coordinate_editor = QtWidgets.QPlainTextEdit()
        self.summary_text = QtWidgets.QPlainTextEdit()
        self.calculation_text = QtWidgets.QPlainTextEdit()
        self.apply_coordinate_button = QtWidgets.QPushButton()
        self._coordinate_text_updating = False
        self._current_tree_summary = None
        self.workspace_calls = 0
        self.workflow_calls = 0
        self.action_calls = 0
        self.calculation_calls = 0

    def _document_capabilities(self, mol):  # noqa: ANN001, ANN201
        return SimpleNamespace(coordinate_text_editable=True)

    def _calculation_result_text_for_current_item(self) -> str:
        self.calculation_calls += 1
        return "calculation summary"

    def _apply_workspace_for_current_molecule(self) -> None:
        self.workspace_calls += 1

    def _sync_workflow_bottom_panel(self) -> None:
        self.workflow_calls += 1

    def _update_actions_enabled(self) -> None:
        self.action_calls += 1


def test_coordinate_text_is_deferred_until_coordinate_tab_is_visible(qapp, monkeypatch) -> None:  # noqa: ANN001
    window = _DummyWindow()
    calls = {"xyz": 0}

    def fake_xyz(mol):  # noqa: ANN001, ANN201
        calls["xyz"] += 1
        return "2\nwater\nO 0 0 0\nH 0 0 1\n"

    monkeypatch.setattr(view_state_module, "molecule_to_xyz_text", fake_xyz)

    window._refresh_side_texts(update_coordinate=True)
    assert calls["xyz"] == 0
    assert window.coordinate_editor.toPlainText() == ""
    assert window._coordinate_text_dirty is True

    window.tabs.index = 1
    window._on_side_text_tab_changed(1)
    assert calls["xyz"] == 1
    assert "water" in window.coordinate_editor.toPlainText()
    assert window._coordinate_text_dirty is False


def test_summary_and_calculation_text_are_lazy_and_cached(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    window._current_tree_summary = "tree summary"

    window._refresh_side_texts(update_coordinate=False)
    assert window.summary_text.toPlainText() == ""
    assert window.calculation_text.toPlainText() == ""
    assert window.calculation_calls == 0

    window.tabs.index = 2
    window._on_side_text_tab_changed(2)
    assert window.summary_text.toPlainText() == "tree summary\n"

    window.tabs.index = 3
    window._on_side_text_tab_changed(3)
    assert window.calculation_text.toPlainText() == "calculation summary"
    assert window.calculation_calls == 1

    window._on_side_text_tab_changed(3)
    assert window.calculation_calls == 1
