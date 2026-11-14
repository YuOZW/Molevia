from __future__ import annotations

import numpy as np
import pytest


def test_alt_drag_transform_origin_is_selected_atom_centroid_not_molecule_center() -> None:
    pytest.importorskip("PySide6")
    pytest.importorskip("vtkmodules")

    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    positions = np.asarray(
        [
            [100.0, 0.0, 0.0],  # far-away unselected atom shifts whole-molecule center
            [0.0, 0.0, 0.0],
            [2.0, 0.0, 0.0],
        ],
        dtype=np.float64,
    )
    selected = [1, 2]

    origin = VTKMoleculeView._selection_transform_center(positions, selected)

    assert np.allclose(origin, [1.0, 0.0, 0.0])
    assert not np.allclose(origin, positions.mean(axis=0))


def test_alt_right_drag_rotation_keeps_selected_centroid_fixed() -> None:
    pytest.importorskip("PySide6")
    pytest.importorskip("vtkmodules")

    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    mol = Molecule(
        name="pivot",
        path="",
        atoms=[
            Atom("C", 100.0, 0.0, 0.0),  # unselected; would expose whole-molecule pivot bugs
            Atom("C", 0.0, 0.0, 0.0),
            Atom("C", 2.0, 0.0, 0.0),
        ],
    )
    view = VTKMoleculeView.__new__(VTKMoleculeView)
    view.molecule = mol
    view._transform_drag_mode = "rotate"
    view._transform_start_pos = (0, 0)
    view._transform_indices = [1, 2]
    view._transform_initial_positions = np.asarray([atom.pos() for atom in mol.atoms[1:3]], dtype=np.float64)
    view._transform_origin = np.asarray([1.0, 0.0, 0.0], dtype=np.float64)
    view._transform_view_up = np.asarray([0.0, 1.0, 0.0], dtype=np.float64)
    view._transform_view_right = np.asarray([1.0, 0.0, 0.0], dtype=np.float64)
    view.preview_geometry_after_edit = lambda: None

    VTKMoleculeView._update_selected_atom_transform(view, 120, 0)

    selected_positions = np.asarray([mol.atoms[i].pos() for i in [1, 2]], dtype=np.float64)
    assert np.allclose(selected_positions.mean(axis=0), [1.0, 0.0, 0.0], atol=1.0e-12)
    assert np.allclose(mol.atoms[0].pos(), [100.0, 0.0, 0.0])


def test_begin_alt_drag_transform_resets_vtk_camera_drag_state() -> None:
    pytest.importorskip("PySide6")
    pytest.importorskip("vtkmodules")

    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    class _Camera:
        def GetViewUp(self):  # noqa: N802
            return (0.0, 1.0, 0.0)

    class _Renderer:
        def GetActiveCamera(self):  # noqa: N802
            return _Camera()

    mol = Molecule(
        name="begin",
        path="",
        atoms=[Atom("C", 100.0, 0.0, 0.0), Atom("C", 0.0, 0.0, 0.0), Atom("C", 2.0, 0.0, 0.0)],
    )
    view = VTKMoleculeView.__new__(VTKMoleculeView)
    view.molecule = mol
    view.selected_atoms = [1, 2]
    view.renderer = _Renderer()
    calls: list[tuple[str, object]] = []
    view.reset_interaction_state = lambda *, after_menu=False: calls.append(("reset", after_menu))
    view._sync_vtk_interactor_event_position = lambda x, y: calls.append(("sync", (x, y)))
    view.begin_edit = lambda: calls.append(("begin", None))
    view._world_to_display = lambda p: (0.0, 0.0, 0.5)
    view._camera_right_vector = lambda: np.asarray([1.0, 0.0, 0.0], dtype=np.float64)

    assert VTKMoleculeView._begin_selected_atom_transform(view, "rotate", 10, 20) is True

    assert calls[:3] == [("reset", False), ("sync", (10, 20)), ("begin", None)]
    assert np.allclose(view._transform_origin, [1.0, 0.0, 0.0])


def test_alt_right_drag_vertical_rotation_uses_qt_intuitive_sign_after_vtk_y_flip() -> None:
    pytest.importorskip("PySide6")
    pytest.importorskip("vtkmodules")

    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    mol = Molecule(
        name="vertical-sign",
        path="",
        atoms=[
            # A point in front of the pivot is the clearest screen-space probe:
            # with a default camera, dragging the mouse upward should move this
            # point upward on screen.  Because eventFilter converts Qt Y to VTK
            # display Y, an upward mouse drag arrives here as a positive dy.
            Atom("C", 0.0, 0.0, 1.0),
        ],
    )
    view = VTKMoleculeView.__new__(VTKMoleculeView)
    view.molecule = mol
    view._transform_drag_mode = "rotate"
    view._transform_start_pos = (0, 0)
    view._transform_indices = [0]
    view._transform_initial_positions = np.asarray([[0.0, 0.0, 1.0]], dtype=np.float64)
    view._transform_origin = np.asarray([0.0, 0.0, 0.0], dtype=np.float64)
    view._transform_view_up = np.asarray([0.0, 1.0, 0.0], dtype=np.float64)
    view._transform_view_right = np.asarray([1.0, 0.0, 0.0], dtype=np.float64)
    view.preview_geometry_after_edit = lambda: None

    # Actual mouse-up after Qt->VTK conversion means y increases here.
    VTKMoleculeView._update_selected_atom_transform(view, 0, 40)

    assert mol.atoms[0].y > 0.0
