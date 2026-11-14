from __future__ import annotations

from types import SimpleNamespace

import pytest

QtCore = pytest.importorskip("PySide6.QtCore")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui import main_window_file_actions as file_actions_module
from molecule_editor.gui.main_window_constants import SUMMARY_ROLE, TREE_SUMMARY_LAZY_ROLE
from molecule_editor.gui.main_window_file_actions import MainWindowFileActionsMixin


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class _DummyWindow(MainWindowFileActionsMixin):
    def __init__(self) -> None:
        self.tree = QtWidgets.QTreeWidget()
        self.molecules = []
        self._undo = {}
        self._redo = {}
        self._mol_tree_items = {}
        self._file_tree_items = {}
        self._current_tree_summary = None
        self.tabs = SimpleNamespace(setCurrentIndex=lambda index: None)

    def _assign_file_view_center(self, file_path, mols):  # noqa: ANN001, ANN201
        return None

    def _compute_common_view_center(self, mols):  # noqa: ANN001, ANN201
        return None

    def _default_camera_projection_for_molecule(self, mol):  # noqa: ANN001, ANN201
        return "perspective"

    def _molecule_tree_title(self, mol, fallback):  # noqa: ANN001, ANN201
        return fallback or mol.name

    def _set_tree_item_base_title(self, item, title, mol):  # noqa: ANN001, ANN201
        item.setData(0, QtCore.Qt.UserRole + 5, title)

    def _display_molecule_from_tree(self, mol, reset_camera=False):  # noqa: ANN001, ANN201
        return None

    def _update_tool_area(self, item):  # noqa: ANN001, ANN201
        return None

    def _refresh_side_texts(self, update_coordinate=True):  # noqa: ANN001, ANN201
        return None

    def _gaussian_job_type_label(self, job_type):  # noqa: ANN001, ANN201
        return str(job_type)

    def _gaussian_step_label(self, mol, ordinal):  # noqa: ANN001, ANN201
        return f"Step {ordinal}"


def _mol(name: str = "mol") -> Molecule:
    return Molecule(
        name=name,
        path="",
        atoms=[Atom("C", 0, 0, 0), Atom("H", 0, 0, 1)],
        bonds=[Bond(0, 1, 1)],
        source_format="xyz",
    )


def test_xyz_trajectory_tree_summary_is_lazy_and_resolved_once(qapp, monkeypatch) -> None:  # noqa: ANN001
    window = _DummyWindow()
    calls = {"summary": 0}

    def fake_summary(mol):  # noqa: ANN001, ANN201
        calls["summary"] += 1
        return f"FULL SUMMARY {mol.name}"

    monkeypatch.setattr(file_actions_module, "molecule_summary_text", fake_summary)

    mols = [_mol("frame1"), _mol("frame2")]
    window._add_file_group("traj.xyz", mols, activate=False)

    assert calls["summary"] == 0
    file_item = window.tree.topLevelItem(0)
    child = file_item.child(0)
    assert child.data(0, TREE_SUMMARY_LAZY_ROLE) == "molecule"
    assert "FULL SUMMARY" not in str(child.data(0, SUMMARY_ROLE))

    resolved = window._resolve_tree_item_summary(child)
    assert resolved == "FULL SUMMARY frame1"
    assert calls["summary"] == 1
    assert child.data(0, TREE_SUMMARY_LAZY_ROLE) == ""

    resolved_again = window._resolve_tree_item_summary(child)
    assert resolved_again == "FULL SUMMARY frame1"
    assert calls["summary"] == 1


def test_molecule_summary_cache_invalidates_when_symbols_change(qapp, monkeypatch) -> None:  # noqa: ANN001
    window = _DummyWindow()
    mol = _mol("cache")
    calls = {"summary": 0}

    def fake_summary(m):  # noqa: ANN001, ANN201
        calls["summary"] += 1
        return "symbols=" + ",".join(atom.symbol for atom in m.atoms)

    monkeypatch.setattr(file_actions_module, "molecule_summary_text", fake_summary)

    assert window._cached_molecule_summary_text(mol) == "symbols=C,H"
    assert window._cached_molecule_summary_text(mol) == "symbols=C,H"
    assert calls["summary"] == 1

    mol.atoms[1].symbol = "O"
    mol.modified = True
    assert window._cached_molecule_summary_text(mol) == "symbols=C,O"
    assert calls["summary"] == 2
