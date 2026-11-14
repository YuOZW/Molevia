from __future__ import annotations

from types import SimpleNamespace

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from molecule_editor.core.coordinate_text import COORDINATE_TEXT_FORMATS, molecule_to_coordinate_text
from molecule_editor.core.coordinate_text_parser import parse_coordinate_text
from molecule_editor.core.models import Atom, Bond, Molecule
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


class _Tabs:
    def currentIndex(self) -> int:
        return 1


class _StatusBar:
    def __init__(self) -> None:
        self.message = ""

    def showMessage(self, message: str, timeout: int = 0) -> None:  # noqa: N802
        self.message = message


class _View(SimpleNamespace):
    def __init__(self, molecule: Molecule) -> None:
        super().__init__(molecule=molecule)
        self.updated = False

    def update_geometry_after_edit(self) -> None:
        self.updated = True


class _CoordinateWindow(MainWindowViewStateMixin):
    def __init__(self) -> None:
        self.view = _View(Molecule("water", "", [Atom("O", 0, 0, 0), Atom("H", 0, 0, 1)], [Bond(0, 1, 1)]))
        self.tabs = _Tabs()
        self.tree = SimpleNamespace(currentItem=lambda: None)
        self.coordinate_editor = QtWidgets.QPlainTextEdit()
        self.summary_text = QtWidgets.QPlainTextEdit()
        self.calculation_text = QtWidgets.QPlainTextEdit()
        self.apply_coordinate_button = QtWidgets.QPushButton()
        self.coordinate_format_combo = QtWidgets.QComboBox()
        for fmt in COORDINATE_TEXT_FORMATS:
            self.coordinate_format_combo.addItem(fmt.label, fmt.key)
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


def test_coordinate_text_all_supported_display_formats_are_available_1_1_184(qapp) -> None:  # noqa: ANN001
    mol = Molecule("water", "", [Atom("O", 0, 0, 0.1), Atom("H", 0, 0.7, -0.4)], [Bond(0, 1, 1)])
    expected_formats = {"xyz", "gaussian", "pdb", "mol", "sdf", "mol2", "cif"}
    assert {fmt.key for fmt in COORDINATE_TEXT_FORMATS} == expected_formats

    generated = {fmt.key: molecule_to_coordinate_text(mol, fmt.key) for fmt in COORDINATE_TEXT_FORMATS}
    assert generated["xyz"].startswith("2\n")
    assert "#p hf/3-21g" in generated["gaussian"]
    assert generated["pdb"].startswith("HETATM")
    assert "V2000" in generated["mol"]
    assert "$$$$" in generated["sdf"]
    assert "@<TRIPOS>MOLECULE" in generated["mol2"]
    assert "_atom_site_Cartn_x" in generated["cif"]


def test_coordinate_tab_combo_and_auto_paste_parser_work_together_1_1_184(qapp) -> None:  # noqa: ANN001
    window = _CoordinateWindow()

    idx = window.coordinate_format_combo.findData("cif")
    assert idx >= 0
    window.coordinate_format_combo.setCurrentIndex(idx)
    window.on_coordinate_format_changed()
    assert "_atom_site_Cartn_x" in window.coordinate_editor.toPlainText()

    window.coordinate_editor.setPlainText(GAUSSIAN_ORIENTATION)
    window.apply_coordinate_text(silent=True)

    assert [atom.symbol for atom in window.view.molecule.atoms] == ["O", "H", "H"]
    assert window.view.updated is True
    assert window._status.message == "座標を反映しました: Gaussian orientation, 3 atoms"


def test_gaussian_orientation_parse_is_independent_of_display_format_1_1_184() -> None:
    parsed = parse_coordinate_text(GAUSSIAN_ORIENTATION, preferred_format="cif")
    assert parsed.format_key == "gaussian_orientation"
    assert len(parsed.molecule.atoms) == 3
