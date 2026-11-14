from __future__ import annotations

import pytest

from tests.qt_test_utils import make_qt_app

from molecule_editor.core.documents import annotate_document_kind
from molecule_editor.core.models import Atom, Molecule


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _mol(name: str, *, source_format: str = "xyz") -> Molecule:
    mol = Molecule(
        name=name,
        path="",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 1.0)],
        bonds=[],
        source_format=source_format,
    )
    annotate_document_kind(mol, "crystal" if source_format == "cif" else "molecule")
    if source_format == "cif":
        mol.metadata["crystal_view"] = True
        mol.metadata["cif_data_block_name"] = name
    return mol


def test_add_file_group_activation_displays_once_while_selecting_file_root(qt_app) -> None:
    from PySide6 import QtCore

    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol_a = _mol("frame-a")
        mol_b = _mol("frame-b")
        calls: list[tuple[Molecule, bool]] = []
        original_display = win._display_molecule_from_tree

        def recording_display(mol: Molecule, *, reset_camera: bool = False) -> None:
            calls.append((mol, reset_camera))
            original_display(mol, reset_camera=reset_camera)

        win._display_molecule_from_tree = recording_display  # type: ignore[method-assign]

        win._add_file_group("multi.xyz", [mol_a, mol_b], activate=True)

        root = win.tree.topLevelItem(0)
        assert win.tree.currentItem() is root
        assert win.view.molecule is mol_b
        assert calls == [(mol_b, True)]
        assert root.data(0, QtCore.Qt.UserRole) is not None
    finally:
        win.close()


def test_single_file_group_activation_displays_once(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _mol("single")
        calls: list[tuple[Molecule, bool]] = []
        original_display = win._display_molecule_from_tree

        def recording_display(display_mol: Molecule, *, reset_camera: bool = False) -> None:
            calls.append((display_mol, reset_camera))
            original_display(display_mol, reset_camera=reset_camera)

        win._display_molecule_from_tree = recording_display  # type: ignore[method-assign]

        win._add_file_group("single.xyz", [mol], activate=True)

        root = win.tree.topLevelItem(0)
        assert win.tree.currentItem() is root
        assert win.view.molecule is mol
        assert calls == [(mol, True)]
    finally:
        win.close()
