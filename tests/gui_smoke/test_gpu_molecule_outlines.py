"""Check real Windows OpenGL frames, including the interval before mouse release."""

from __future__ import annotations

import numpy as np
import pytest
from PySide6 import QtCore, QtTest
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkOutputWindow
from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter

from molecule_editor.config.constants import (
    INTERACTIVE_BOND_TUBE_LOD_ATOM_THRESHOLD,
    LARGE_SCENE_LOD_ATOM_THRESHOLD,
    STYLE_MODES,
)
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.molecule_view import VTKMoleculeView


@pytest.fixture
def view(qtbot, monkeypatch):
    monkeypatch.delenv("MOLEVIA_OUTLINE_BACKEND", raising=False)
    output = vtkOutputWindow.GetInstance()
    errors = []
    observer = output.AddObserver("ErrorEvent", lambda *_: errors.append("VTK error"))
    widget = VTKMoleculeView()
    qtbot.addWidget(widget)
    widget.resize(640, 480)
    widget.show()
    qtbot.waitExposed(widget)
    widget.set_axes_visible(False)
    widget.set_style_mode("Flat")
    widget.set_molecule(Molecule("pair", "", [Atom("H", -1.55, 0, 0), Atom("H", 1.55, 0, 0)], [Bond(0, 1)]))
    widget.set_outline_emphasis_enabled(True)
    try:
        yield widget
    finally:
        output.RemoveObserver(observer)
    assert not errors


def _pixels(view):
    # Inspect the last displayed frame. The export API changes quality and renders again.
    capture = vtkWindowToImageFilter()
    capture.SetInput(view.render_window)
    capture.ReadFrontBufferOff()
    capture.ShouldRerenderOff()
    capture.Update()
    data = capture.GetOutput()
    w, h, _ = data.GetDimensions()
    return vtk_to_numpy(data.GetPointData().GetScalars()).reshape(h, w, 3).copy()


@pytest.mark.parametrize("mode", ["Ball-and-stick", "CPK", "VDW"])
def test_outlines_are_drawn_during_camera_drag(view, qtbot, mode):
    view.set_display_mode(mode)
    camera = view.renderer.GetActiveCamera()
    camera.ParallelProjectionOn()
    camera.SetFocalPoint(0, 0, 0)
    camera.SetPosition(0, 0, 12)
    camera.SetViewUp(0, 1, 0)
    camera.SetParallelScale(2.25)
    view.renderer.ResetCameraClippingRange()
    view.render_window.Render()
    widget = view.vtk_widget
    start = widget.rect().center()
    end = start + QtCore.QPoint(35, 25)
    before = camera.GetPosition()
    QtTest.QTest.mousePress(widget, QtCore.Qt.MouseButton.RightButton, pos=start)
    try:
        QtTest.QTest.mouseMove(widget, end)
        qtbot.waitUntil(lambda: camera.GetPosition() != before)
        assert view._camera_interaction_active
        assert not view._outline_temporarily_hidden
        assert view.atom_actor.GetVisibility()
        assert view.atom_outline_actor is None
        assert not view.bond_outline_actors
        assert view.atom_actor.GetMapper().IsA("vtkGlyph3DMapper")
        assert view.atom_actor.GetShaderProperty().GetNumberOfShaderReplacements() > 0
        assert len(view.bond_actors) == int(mode == "Ball-and-stick")
        pixels = _pixels(view)
        ink = pixels.max(axis=2) < 90
        # The unlit H interiors, background and unlit grey bond all exceed 90.
        # The outer thirds contain the spheres. Only the tube crosses the centre.
        third = ink.shape[1] // 3
        assert ink[:, :third].sum() > 40
        assert ink[:, -third:].sum() > 40
        if mode == "Ball-and-stick":
            assert ink[:, third:-third].sum() > 40
    finally:
        QtTest.QTest.mouseRelease(widget, QtCore.Qt.MouseButton.RightButton, pos=end)
    qtbot.waitUntil(lambda: not view._static_quality_timer.isActive())
    view.render_window.Render()
    assert (_pixels(view).max(axis=2) < 90).sum() > 80
    view.set_outline_emphasis_enabled(False)
    view.render_window.Render()
    assert (_pixels(view).max(axis=2) < 90).sum() == 0


@pytest.mark.parametrize("parallel", [False, True])
def test_outline_hit_depth_matches_picking_and_tiled_transparent_export(view, parallel):
    # Two sphere centres on one camera ray. Reversing the camera must change
    # both the visible colour and the atom picked at the same screen pixel.
    view.set_display_mode("VDW")
    view.set_molecule(Molecule("depth", "", [Atom("O", 0, 0, 1.0), Atom("H", 0, 0, -1.0)]))
    camera = view.renderer.GetActiveCamera()
    camera.SetParallelProjection(parallel)
    camera.SetParallelScale(2.4)
    camera.SetViewAngle(30)
    camera.SetFocalPoint(0, 0, 0)
    camera.SetViewUp(0, 1, 0)
    for side, expected in [(1, 0), (-1, 1)]:
        camera.SetPosition(0, 0, side * 11)
        view.renderer.ResetCameraClippingRange()
        view.render_window.Render()
        pixels = _pixels(view)
        h, w = pixels.shape[:2]
        assert view._pick_atom_by_ray(w // 2, h // 2, strict=True) == expected
        centre = pixels[h // 2, w // 2]
        assert centre[0] > 180
        assert (centre[1] < 50) if expected == 0 else (centre[1] > 180)
        assert (pixels.max(axis=2) < 90).sum() > 200
    original_bounds = view.atom_actor.GetBounds()
    exported = view.capture_qimage(transparent=True, scale=2)
    assert exported.width() == 2 * w and exported.height() == 2 * h
    assert exported.pixelColor(0, 0).alpha() == 0
    assert exported.pixelColor(w, h).alpha() == 255
    assert exported.pixelColor(w, h).green() > 180
    assert any(
        exported.pixelColor(x, h).alpha() > 200 and exported.pixelColor(x, h).value() < 90
        for x in range(w)
    )
    assert view.atom_actor.GetBounds() == original_bounds
    assert view.atom_actor.GetMapper().GetSource(0).GetNumberOfPoints() == 6


def test_outline_material_changes_and_geometry_updates_reuse_the_scene(view):
    atom, tube = view.atom_actor, view.bond_actors[0]
    for style in [*STYLE_MODES, "Flat"]:
        view.set_style_mode(style)
        view.render_window.Render()
        assert view.atom_actor is atom and view.bond_actors == [tube]
        assert bool(atom.GetProperty().GetBackfaceCulling()) == (style != "Glass")
        assert bool(tube.GetForceTranslucent()) == (style == "Glass")
        assert (_pixels(view).min(axis=2) < 215).sum() > 400
    view.molecule.atoms[0].set_pos((-0.9, 0.25, 0.0))
    view.update_geometry_after_edit()
    view.render_window.Render()
    assert view.atom_actor is atom and view.bond_actors == [tube]
    np.testing.assert_allclose(view.atom_polydata.GetPoint(0), (-0.9, 0.25, 0.0))
    np.testing.assert_allclose(view.bond_geometry_polydata.GetPoint(0), (-0.9, 0.25, 0.0))


def test_interactive_lod_tubes_keep_the_outline_and_style(view):
    count = INTERACTIVE_BOND_TUBE_LOD_ATOM_THRESHOLD
    atoms = [Atom("C", 1.5 * (i % 60), 1.5 * (i // 60), 0) for i in range(count)]
    bonds = [Bond(i - 1, i) for i in range(count) if i % 60]
    view.set_molecule(Molecule("lod", "", atoms, bonds))
    assert len(view.bond_actors) == len(view.interactive_bond_actors) == 1
    standard, interactive = view.bond_actors[0], view.interactive_bond_actors[0]
    for actor in (standard, interactive):
        assert actor.GetShaderProperty().GetNumberOfShaderReplacements() > 0
    view.set_style_mode("Glass")
    assert interactive.GetProperty().GetOpacity() == standard.GetProperty().GetOpacity() < 1.0
    view.set_style_mode("Flat")
    view._on_interaction_started()
    try:
        view.render_window.Render()
        assert interactive.GetVisibility() and not standard.GetVisibility()
        assert not view._outline_temporarily_hidden
        assert interactive.GetProperty().GetOpacity() == 1.0
    finally:
        view._on_interaction_finished()
        view._switch_to_static_atom_quality()
    assert standard.GetVisibility() and not interactive.GetVisibility()


def test_publication_line_width_and_export_failure_leave_screen_unchanged(view, monkeypatch):
    from molecule_editor.crystal.publication_export import CrystalFigureExportSettings
    from molecule_editor.gui.crystal_figure_png import capture_crystal_figure_png

    view.render_window.Render()
    before = _pixels(view)
    ink = []
    for width in (0.5, 2.0):
        settings = CrystalFigureExportSettings(
            width=640, height=480, dpi=144, margin_mm=0, view_axis=None, line_width_pt=width,
        )
        image = capture_crystal_figure_png(view, settings)
        rgba = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(image.height(), image.width(), 4)
        ink.append(np.count_nonzero((rgba[:, :, 3] > 200) & (rgba[:, :, :3].max(axis=2) < 90)))
    assert ink[1] > ink[0] > 0

    def fail_export(scale, rgba):
        assert view.atom_actor.molevia_outline_width == pytest.approx(1.30 * scale)
        assert view.bond_actors[0].molevia_outline_width == pytest.approx(1.04 * scale)
        raise RuntimeError("Simulated capture error")

    monkeypatch.setattr(view, "_capture_window_image_without_depth_peeling", fail_export)
    with pytest.raises(RuntimeError, match="Simulated capture"):
        view.capture_qimage(transparent=True, scale=3)
    view.render_window.Render()
    np.testing.assert_array_equal(_pixels(view), before)


def test_large_preview_draws_integrated_outlines_without_cpu_silhouettes(view, monkeypatch):
    atoms = [Atom("C", i % 100, i // 100, 0) for i in range(LARGE_SCENE_LOD_ATOM_THRESHOLD)]
    view.set_display_mode("CPK")
    view.set_molecule(Molecule("preview", "", atoms))
    assert view._large_scene_lod_policy.enabled
    assert view._large_scene_lod_policy.outline_emphasis_enabled
    assert view.atom_actor.GetShaderProperty().GetNumberOfShaderReplacements() > 0
    assert view.atom_outline_actor is None
    monkeypatch.setenv("MOLEVIA_OUTLINE_BACKEND", "legacy")
    view.refresh_scene(reset_camera=False)
    assert not view._large_scene_lod_policy.outline_emphasis_enabled
    assert view.atom_actor.GetShaderProperty().GetNumberOfShaderReplacements() == 0
    assert view.atom_outline_actor is None


def test_perspective_zoom_inside_a_sphere_or_across_its_near_surface(view):
    from molecule_editor.rendering.styles import atom_radius

    view.set_display_mode("VDW")
    view.set_molecule(Molecule("close-up", "", [Atom("O", 0, 0, 0)]))
    camera = view.renderer.GetActiveCamera()
    camera.ParallelProjectionOff()
    camera.SetFocalPoint(0, 0, 0)
    camera.SetViewAngle(30)
    radius = atom_radius("O", "VDW")
    for distance, near in [(0.8, None), (1.0, None), (1.1, 0.4)]:
        camera.SetPosition(0, 0, distance * radius)
        view.renderer.ResetCameraClippingRange()
        if near is not None:
            camera.SetClippingRange(near, 10)
        view.render_window.Render()
        pixels = _pixels(view)
        assert pixels[:, :, 0].min() > 180 and pixels[:, :, 1].max() < 50


def test_comparison_overlay_copies_outline_material_and_renders_translucent_back_faces(view, qtbot):
    from molecule_editor.gui.crystal_comparison_overlay import build_comparison_overlay

    overlay = VTKMoleculeView()
    qtbot.addWidget(overlay)
    overlay.resize(640, 480)
    overlay.show()
    qtbot.waitExposed(overlay)
    build_comparison_overlay(overlay, view, view, {"rotation": np.eye(3), "translation": [0, 1, 0]})
    spheres = [
        actor for actor in overlay._crystal_measurement_actors
        if getattr(actor, "molevia_gpu_outline", None) == "sphere"
    ]
    assert len(spheres) == 2
    reference, mobile = spheres
    assert reference.GetShaderProperty() is not mobile.GetShaderProperty()
    assert reference.GetShaderProperty() is not view.atom_actor.GetShaderProperty()
    assert reference.GetProperty().GetBackfaceCulling()
    assert not mobile.GetProperty().GetBackfaceCulling()
    assert mobile.GetProperty().GetOpacity() == pytest.approx(0.65)
    assert mobile.molevia_outline_width == view.atom_actor.molevia_outline_width
    overlay.renderer.UseDepthPeelingOn()
    overlay.render_window.Render()
    assert (_pixels(overlay).max(axis=2) < 90).sum() > 40
