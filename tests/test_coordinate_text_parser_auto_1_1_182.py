from __future__ import annotations

from molecule_editor.core.coordinate_text_parser import parse_coordinate_text, update_molecule_from_coordinate_text
from molecule_editor.core.models import Atom, Molecule


def test_parse_gaussian_standard_orientation_paste_1_1_182() -> None:
    text = """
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
    parsed = parse_coordinate_text(text, preferred_format="xyz")

    assert parsed.format_key == "gaussian_orientation"
    assert parsed.label == "Gaussian orientation"
    assert [atom.symbol for atom in parsed.molecule.atoms] == ["O", "H", "H"]
    assert parsed.molecule.atoms[0].z == 0.11779


def test_update_molecule_from_coordinate_text_accepts_general_coordinate_rows_1_1_182() -> None:
    mol = Molecule("old", "", [Atom("C", 9.0, 9.0, 9.0)])

    parsed = update_molecule_from_coordinate_text(
        mol,
        "C 0.0 0.0 0.0\nH 0.0 0.0 1.1\nH 1.0 0.0 0.0\n",
        preferred_format="xyz",
    )

    assert parsed.format_key in {"xyz", "coordinate_rows"}
    assert [atom.symbol for atom in mol.atoms] == ["C", "H", "H"]
    assert mol.modified is True


def test_parse_coordinate_text_respects_selected_non_xyz_format_1_1_182() -> None:
    pdb = """HETATM    1  O1  MOL A   1       0.000   0.000   0.118  1.00  0.00           O
HETATM    2  H1  MOL A   1       0.000   0.755  -0.471  1.00  0.00           H
HETATM    3  H2  MOL A   1       0.000  -0.755  -0.471  1.00  0.00           H
END
"""

    parsed = parse_coordinate_text(pdb, preferred_format="pdb")

    assert parsed.format_key == "pdb"
    assert len(parsed.molecule.atoms) == 3
    assert parsed.molecule.atoms[0].symbol == "O"


def test_coordinate_tab_apply_accepts_gaussian_orientation_text_1_1_182() -> None:
    QtWidgets = __import__("PySide6.QtWidgets", fromlist=["QtWidgets"])
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from types import SimpleNamespace
    from molecule_editor.core.coordinate_text import COORDINATE_TEXT_FORMATS
    from molecule_editor.gui.main_window_view_state import MainWindowViewStateMixin

    class _StatusBar:
        def __init__(self) -> None:
            self.message = ""

        def showMessage(self, message: str, timeout: int = 0) -> None:  # noqa: N802
            self.message = message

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

    window = _Window()
    window.coordinate_editor.setPlainText(
        """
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
    )

    window.apply_coordinate_text(silent=True)

    assert [atom.symbol for atom in window.view.molecule.atoms] == ["O", "H", "H"]
    assert window.view.updated is True
    assert "Gaussian orientation" in window._status.message
