from __future__ import annotations

import pytest

from tests.qt_test_utils import make_qt_app

from molecule_editor.core.documents import annotate_document_kind
from molecule_editor.core.models import Atom, Molecule


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _molecule(kind: str = "molecule") -> Molecule:
    mol = Molecule("water", "", [Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 1.0)], source_format="xyz")
    annotate_document_kind(mol, kind)
    if kind == "crystal":
        mol.source_format = "cif"
        mol.metadata["crystal_view"] = True
    return mol


def test_vtk_view_manual_camera_projection_switch(qt_app) -> None:
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    view = VTKMoleculeView()
    try:
        camera = view.renderer.GetActiveCamera()
        view.set_camera_projection_mode("Perspective", render=False)
        assert view.camera_projection_mode == "Perspective"
        assert camera.GetParallelProjection() == 0

        view.set_camera_projection_mode("Orthographic", render=False)
        assert view.camera_projection_mode == "Orthographic"
        assert camera.GetParallelProjection() == 1
    finally:
        view.close()


def test_vtk_view_defaults_molecule_to_perspective_and_crystal_to_orthographic(qt_app) -> None:
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    view = VTKMoleculeView()
    try:
        camera = view.renderer.GetActiveCamera()
        view.set_molecule(_molecule("molecule"), reset_camera=True)
        assert view.camera_projection_mode == "Perspective"
        assert camera.GetParallelProjection() == 0

        view.set_molecule(_molecule("crystal"), reset_camera=True)
        assert view.camera_projection_mode == "Orthographic"
        assert camera.GetParallelProjection() == 1
    finally:
        view.close()


def test_main_window_camera_projection_controls_sync_on_document_change(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _molecule("crystal")
        win._add_molecule(mol, activate=True)
        assert win.view.camera_projection_mode == "Orthographic"
        assert win.camera_projection_combo.currentData() == "Orthographic"
        checked = [a.data() for a in win.camera_projection_group.actions() if a.isChecked()]
        assert checked == ["Orthographic"]

        win._set_camera_projection_mode("Perspective")
        assert win.view.camera_projection_mode == "Perspective"
        assert win.view.renderer.GetActiveCamera().GetParallelProjection() == 0
    finally:
        win.close()
