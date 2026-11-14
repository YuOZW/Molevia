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


GAUSSIAN_ORIENTATION = """
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          8           0        0.000000    0.000000    0.117790
      2          1           0        0.000000    0.755453   -0.471161
      3          1           0        0.000000   -0.755453   -0.471161
 ---------------------------------------------------------------------
"""


class _StatusBar:
    def __init__(self) -> None:
        self.message = ""
        self.timeout = 0

    def showMessage(self, message: str, timeout: int = 0) -> None:  # noqa: N802
        self.message = message
        self.timeout = timeout


class _View(SimpleNamespace):
    def __init__(self, molecule):  # noqa: ANN001
        super().__init__(molecule=molecule)
        self.updated = False

    def update_geometry_after_edit(self) -> None:
        self.updated = True


class _Window(MainWindowViewStateMixin):
    def __init__(self) -> None:
        self.view = _View(Molecule("old", "", [Atom("C", 9, 9, 9)]))
        self.coordinate_editor = QtWidgets.QPlainTextEdit()
        self.summary_text = QtWidgets.QPlainTextEdit()
        self.calculation_text = QtWidgets.QPlainTextEdit()
        self.coordinate_format_combo = QtWidgets.QComboBox()
        for fmt in COORDINATE_TEXT_FORMATS:
            self.coordinate_format_combo.addItem(fmt.label, fmt.key)
        self.tabs = SimpleNamespace(currentIndex=lambda: 1)
        self.tree = SimpleNamespace(currentItem=lambda: None)
        self._coordinate_text_updating = False
        self._undo = {}
        self._status = _StatusBar()

    def _document_capabilities(self, mol):  # noqa: ANN001, ANN201
        return SimpleNamespace(coordinate_text_editable=True)

    def _push_undo_snapshot(self) -> None:
        self._undo.setdefault(id(self.view.molecule), []).append("snapshot")

    def _mark_side_texts_dirty(self, **kwargs) -> None:  # noqa: ANN003
        self._dirty_kwargs = kwargs

    def _refresh_side_texts(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        self._refreshed = True

    def statusBar(self):  # noqa: ANN201, N802
        return self._status


def test_coordinate_apply_status_reports_detected_format_and_atom_count_1_1_183(qapp) -> None:  # noqa: ANN001
    window = _Window()
    window.coordinate_editor.setPlainText(GAUSSIAN_ORIENTATION)

    window.apply_coordinate_text(silent=True)

    assert [atom.symbol for atom in window.view.molecule.atoms] == ["O", "H", "H"]
    assert window.view.updated is True
    assert window._status.message == "座標を反映しました: Gaussian orientation, 3 atoms"
