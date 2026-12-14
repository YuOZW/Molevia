from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PySide6 import QtGui, QtTest, QtWidgets

from molecule_editor.core.molecule_io import read_cif
from molecule_editor.core.models import CubeData
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.gui.molecule_view import VTKMoleculeView
from molecule_editor.rendering.volume import volume_grid_to_vtk_image

ARTIFACT_DIR = Path("test_calculation_logs/gui_debug/beta_runs/20261115_transparency_quality_ellipsoid_outline_01")


def _rgba_array(image: QtGui.QImage) -> np.ndarray:
    image = image.convertToFormat(QtGui.QImage.Format.Format_RGBA8888)
    data = np.frombuffer(bytes(image.constBits()[: image.sizeInBytes()]), dtype=np.uint8)
    return data.reshape(image.height(), image.bytesPerLine())[:, : image.width() * 4].reshape(image.height(), image.width(), 4)


def _attach_translucent_surface(view: VTKMoleculeView) -> None:
    axis = np.linspace(-2.0, 2.0, 28, dtype=np.float32)
    xx, yy, zz = np.meshgrid(axis, axis, axis, indexing="ij")
    values = np.exp(-(xx * xx + yy * yy + zz * zz) / 1.2).astype(np.float32)
    grid = VolumeGrid(
        dimensions=(28, 28, 28),
        origin=(-2.0, -2.0, -2.0),
        axes=((4.0 / 27.0, 0.0, 0.0), (0.0, 4.0 / 27.0, 0.0), (0.0, 0.0, 4.0 / 27.0)),
        values=values,
    )
    cube = CubeData(
        "in-memory transparency quality fixture",
        volume_grid_to_vtk_image(grid, scalar_name="orbital"),
        grid.scalar_range,
        kind="molecular_orbital",
        grid=grid,
    )
    view.attach_cube(cube, isovalue=0.25)


def test_transparent_and_opaque_captures_have_equivalent_quality() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    view = VTKMoleculeView()
    view.resize(720, 560)
    view.show()
    try:
        QtTest.QTest.qWait(150)
        molecule = read_cif("tests/fixtures/crystal/disorder_adp.cif")
        view.set_molecule(molecule)
        view.set_atom_label_mode("element")
        view.set_force_arrows(
            np.tile([1.0, 0.3, 0.1], (len(molecule.atoms), 1)),
            visible=True,
            scale_mode="absolute",
            absolute_scale=4.0,
            max_length=5.0,
        )
        _attach_translucent_surface(view)
        QtTest.QTest.qWait(150)
        assert app.platformName().lower() != "offscreen"
        original_quality = (
            view.render_window.GetMultiSamples(),
            view.renderer.GetUseFXAA(),
            view.renderer.GetUseDepthPeeling(),
            view.renderer.GetUseShadows(),
        )

        for scale in (1, 2):
            opaque = view.capture_qimage(transparent=False, scale=scale)
            transparent = view.capture_qimage(transparent=True, scale=scale)
            assert opaque.size() == transparent.size()
            assert transparent.hasAlphaChannel()
            assert transparent.pixelColor(0, 0).alpha() == 0

            composited_white = QtGui.QImage(transparent.size(), QtGui.QImage.Format.Format_RGB888)
            composited_white.fill(QtGui.QColor("white"))
            painter = QtGui.QPainter(composited_white)
            painter.drawImage(0, 0, transparent)
            painter.end()
            opaque_rgb = _rgba_array(opaque)[:, :, :3].astype(np.int16)
            transparent_rgb = _rgba_array(composited_white)[:, :, :3].astype(np.int16)
            delta = np.abs(opaque_rgb - transparent_rgb)
            assert int(delta.max()) <= 2
            assert float(delta.mean()) < 0.05
        assert original_quality == (
            view.render_window.GetMultiSamples(),
            view.renderer.GetUseFXAA(),
            view.renderer.GetUseDepthPeeling(),
            view.renderer.GetUseShadows(),
        )
    finally:
        view.close()
        QtTest.QTest.qWait(50)
        del app


@pytest.mark.parametrize("backend", ["gpu", "legacy"])
def test_ellipsoid_outline_uses_ellipsoid_geometry_and_restores_sphere_outline(monkeypatch, backend) -> None:
    monkeypatch.setenv("MOLEVIA_OUTLINE_BACKEND", backend)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    view = VTKMoleculeView()

    def assert_sphere_outline(visible):
        assert view.atom_actor is not None and bool(view.atom_actor.GetVisibility()) == visible
        if backend == "legacy":
            assert view.atom_outline_actor is not None
            assert bool(view.atom_outline_actor.GetVisibility()) == visible
        else:
            assert view.atom_outline_actor is None
            assert view.atom_actor.GetShaderProperty().GetNumberOfShaderReplacements() > 0

    view.resize(720, 560)
    view.show()
    try:
        QtTest.QTest.qWait(150)
        view.set_molecule(read_cif("tests/fixtures/crystal/disorder_adp.cif"))
        view.set_outline_emphasis_enabled(True)
        QtTest.QTest.qWait(150)
        view.set_crystal_ellipsoid_visible(True)
        QtTest.QTest.qWait(150)

        assert app.platformName().lower() != "offscreen"
        assert_sphere_outline(False)
        ellipsoid = view._crystal_overlay_category_actors["ellipsoid"][0]
        outline = view.crystal_ellipsoid_outline_actor
        assert outline is not None and outline.GetVisibility()
        silhouette = outline.GetMapper().GetInputConnection(0, 0).GetProducer()
        assert silhouette.GetClassName() == "vtkPolyDataSilhouette"
        ellipsoid_input = ellipsoid.GetMapper().GetInputConnection(0, 0)
        silhouette_input = silhouette.GetInputConnection(0, 0)
        assert silhouette_input.GetProducer() is ellipsoid_input.GetProducer()

        camera = view.renderer.GetActiveCamera()
        camera.ParallelProjectionOn()
        camera.SetFocalPoint(0.35, 0.0, 0.0)
        camera.SetPosition(0.35, 0.0, 10.0)
        camera.SetViewUp(0.0, 1.0, 0.0)
        camera.SetParallelScale(1.2)
        view.renderer.ResetCameraClippingRange()
        view._render()
        QtTest.QTest.qWait(100)
        ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        view.capture_qimage(transparent=False, scale=1).save(str(ARTIFACT_DIR / "05_ellipsoid_outline_after.png"))
        view.set_crystal_ellipsoid_visible(False)
        QtTest.QTest.qWait(150)
        assert_sphere_outline(True)
        assert view.crystal_ellipsoid_outline_actor is None
        view.capture_qimage(transparent=False, scale=1).save(str(ARTIFACT_DIR / "06_sphere_outline_restored.png"))
        for visible in (True, False, True, False):
            view.set_crystal_ellipsoid_visible(visible)
            QtTest.QTest.qWait(100)
            assert_sphere_outline(not visible)
            if visible:
                assert view.crystal_ellipsoid_outline_actor is not None
                assert view.crystal_ellipsoid_outline_actor.GetVisibility()
            else:
                assert view.crystal_ellipsoid_outline_actor is None
    finally:
        view.close()
        QtTest.QTest.qWait(50)
        del app
