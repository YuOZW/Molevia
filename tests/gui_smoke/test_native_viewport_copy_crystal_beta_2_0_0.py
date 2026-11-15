from __future__ import annotations

import numpy as np
from PySide6 import QtTest, QtWidgets

from molecule_editor.core.molecule_io import read_cif
from molecule_editor.core.models import CubeData
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.gui.molecule_view import VTKMoleculeView
from molecule_editor.rendering.volume import volume_grid_to_vtk_image


def _image_bytes(image) -> bytes:  # noqa: ANN001
    ptr = image.constBits()
    return bytes(ptr[: image.sizeInBytes()])


def _orange_overlay_pixels(image) -> int:  # noqa: ANN001
    rgb = np.frombuffer(_image_bytes(image), dtype=np.uint8).reshape(image.height(), image.bytesPerLine())
    rgb = rgb[:, : image.width() * 3].reshape(image.height(), image.width(), 3)
    red, green, blue = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    return int(np.count_nonzero((red > 180) & (red > green * 1.5) & (green > blue + 20)))


def test_native_capture_includes_force_arrows_and_transparency() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    view = VTKMoleculeView()
    view.resize(720, 560)
    view.show()
    try:
        QtTest.QTest.qWait(200)
        molecule = read_cif("tests/fixtures/crystal/disorder_adp.cif")
        view.set_molecule(molecule)
        QtTest.QTest.qWait(150)
        assert app.platformName().lower() != "offscreen"
        assert view.render_window.GetRenderers().GetNumberOfItems() > 1

        before = view.capture_qimage(transparent=False, scale=1)
        view.set_force_arrows(
            np.tile([1.0, 0.3, 0.1], (len(molecule.atoms), 1)),
            visible=True,
            scale_mode="absolute",
            absolute_scale=4.0,
            max_length=5.0,
        )
        QtTest.QTest.qWait(100)
        with_arrows = view.capture_qimage(transparent=False, scale=1)
        assert view.force_arrow_actor is not None
        assert _orange_overlay_pixels(with_arrows) > _orange_overlay_pixels(before)

        view.clear_force_arrows()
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
            "in-memory orbital surface fixture",
            volume_grid_to_vtk_image(grid, scalar_name="orbital"),
            grid.scalar_range,
            kind="molecular_orbital",
            grid=grid,
        )
        view.attach_cube(cube, isovalue=0.25)
        QtTest.QTest.qWait(100)
        assert any(actor.GetVisibility() for actor in view.mo_actors)
        with_surface = view.capture_qimage(transparent=False, scale=1)
        assert _image_bytes(with_surface) != _image_bytes(before)

        transparent = view.capture_qimage(transparent=True, scale=1)
        assert transparent.hasAlphaChannel()
        assert transparent.pixelColor(0, 0).alpha() == 0
        assert max(
            transparent.pixelColor(x, y).alpha()
            for x, y in (
                (transparent.width() // 2, transparent.height() // 2),
                (transparent.width() // 3, transparent.height() // 3),
            )
        ) > 0
    finally:
        view.close()
        QtTest.QTest.qWait(50)
        del app


def test_crystal_ellipsoid_mode_hides_and_restores_spherical_atoms() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    view = VTKMoleculeView()
    view.resize(720, 560)
    view.show()
    try:
        QtTest.QTest.qWait(150)
        molecule = read_cif("tests/fixtures/crystal/disorder_adp.cif")
        view.set_molecule(molecule)
        QtTest.QTest.qWait(100)
        assert view.atom_actor is not None and view.atom_actor.GetVisibility()

        for visible in (True, False, True, False):
            view.set_crystal_ellipsoid_visible(visible)
            QtTest.QTest.qWait(100)
            assert view.atom_actor is not None
            assert bool(view.atom_actor.GetVisibility()) == (not visible)
            ellipsoid_actors = list(view._crystal_overlay_category_actors["ellipsoid"])
            if visible:
                assert ellipsoid_actors
                assert all(view.renderer.HasViewProp(actor) for actor in ellipsoid_actors)
            else:
                assert not ellipsoid_actors
                assert all(not view.renderer.HasViewProp(actor) for actor in view.crystal_overlay_actors)
    finally:
        view.close()
        QtTest.QTest.qWait(50)
        del app
