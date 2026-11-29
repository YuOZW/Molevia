from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PySide6 import QtGui, QtTest

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.publication_export import CrystalFigureExportSettings
from tests.qt_test_utils import make_qt_app


def test_physical_png_is_fixed_size_with_margin_alpha_and_current_camera(tmp_path: Path):
    app = make_qt_app(require_vtk=True)
    if app.platformName().lower() == "offscreen":
        pytest.skip("This image test requires the Windows rendering platform.")
    from molecule_editor.gui.crystal_figure_png import write_crystal_figure_png
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    view = VTKMoleculeView()
    view.resize(640, 480)
    view.show()
    try:
        QtTest.QTest.qWaitForWindowExposed(view)
        view.initialize()
        view.set_molecule(Molecule("image", "", [Atom("O", 0, 0, 0), Atom("C", 1.3, 0, 0)], [Bond(0, 1)]))
        view.set_atom_label_mode("element")
        view._render(immediate=True)
        settings = CrystalFigureExportSettings(width_mm=88, height_mm=66, dpi=600, margin_mm=3, view_axis=None)
        camera_before = view.camera_state()
        transparent = write_crystal_figure_png(view, tmp_path / "transparent.png", settings)
        assert (transparent.width(), transparent.height()) == (2079, 1559)
        assert transparent.dotsPerMeterX() == round(600 / 0.0254)
        assert transparent.pixelColor(0, 0).alpha() == 0
        assert transparent.pixelColor(60, 60).alpha() == 0
        assert view.camera_state() == camera_before
        raw = np.frombuffer(transparent.constBits(), dtype=np.uint8).reshape(1559, 2079, 4)
        assert np.count_nonzero(raw[:, :, 3] > 100) > 1000
        assert np.count_nonzero(raw[:, :, 3] > 100) < transparent.width() * transparent.height() // 5
        assert np.count_nonzero(raw[:, :, 3] == 0) > 10000
        white = write_crystal_figure_png(view, tmp_path / "white.png", CrystalFigureExportSettings(width_mm=88, height_mm=66, transparent_background=False, view_axis=None))
        assert white.pixelColor(0, 0) == QtGui.QColor("white")
        assert white.pixelColor(60, 60) == QtGui.QColor("white")
        assert white.pixelColor(white.width() // 2, white.height() // 2).alpha() == 255
        assert view.camera_state() == camera_before
        camera = view.renderer.GetActiveCamera()
        camera.Azimuth(70)
        view._render(immediate=True)
        rotated = write_crystal_figure_png(view, tmp_path / "rotated.png", settings)
        assert rotated != transparent
        assert QtGui.QImage(str(tmp_path / "transparent.png")).convertToFormat(QtGui.QImage.Format_RGBA8888) == transparent
    finally:
        view.close()
        app.processEvents()


def test_publication_png_depth_and_font_fallback(tmp_path: Path):
    app = make_qt_app(require_vtk=True)
    if app.platformName() != "windows":
        pytest.skip("Requires the Windows Qt platform and VTK rendering")
    from molecule_editor.gui.crystal_figure_png import _font_omissions, write_crystal_figure_png
    from molecule_editor.gui.molecule_view import VTKMoleculeView
    from vtkmodules.vtkFiltersSources import vtkPlaneSource
    from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper

    view = VTKMoleculeView()
    view.resize(640, 480)
    view.show()
    try:
        assert QtTest.QTest.qWaitForWindowExposed(view)
        view.initialize()
        view.set_molecule(Molecule("overlap", "", [Atom("C", 0, 0, -2)]))
        view.set_atom_label_mode("element")
        view._render(immediate=True)
        label = next(item for item in view.label_items if item.actor.GetVisibility())
        example = "\u7d50\u6676 \u00c5 x\u00b2"
        label.mapper.SetInput(example)
        view.atom_actor.SetVisibility(False)
        for z, color in ((-0.35, (0, 0, 1)), (0.35, (1, 0, 0))):
            plane = vtkPlaneSource()
            plane.SetOrigin(-2, -2, z)
            plane.SetPoint1(2, -2, z)
            plane.SetPoint2(-2, 2, z)
            mapper = vtkPolyDataMapper()
            mapper.SetInputConnection(plane.GetOutputPort())
            actor = vtkActor()
            actor.SetMapper(mapper)
            actor.GetProperty().SetColor(*color)
            actor.GetProperty().SetOpacity(0.5)
            actor.GetProperty().LightingOff()
            view.renderer.AddActor(actor)

        camera = view.renderer.GetActiveCamera()
        camera.SetParallelProjection(True)
        camera.SetParallelScale(3)
        camera.SetFocalPoint(0, 0, 0)
        camera.SetPosition(0, 0, 10)
        camera.SetViewUp(0, 1, 0)
        view.renderer.ResetCameraClippingRange()
        settings = CrystalFigureExportSettings(width=760, height=530, dpi=300, view_axis=None)
        rgba = write_crystal_figure_png(view, tmp_path / "depth-font.png", settings)
        assert rgba.text("Molevia translucency") == "depth peeling"
        first = rgba.pixelColor(380, 195)
        assert first.alpha() == pytest.approx(191, abs=2)
        assert first.red() > first.blue()
        alpha = first.alphaF()
        on_black = np.array(first.getRgb()[:3]) * alpha
        np.testing.assert_allclose(on_black, [128, 0, 64], atol=3)
        np.testing.assert_allclose(on_black + 255 * (1 - alpha), [192, 64, 128], atol=3)
        camera.SetPosition(0, 0, -10)
        view.renderer.ResetCameraClippingRange()
        reverse = write_crystal_figure_png(view, tmp_path / "depth-reversed.png", settings)
        opposite = reverse.pixelColor(380, 195)
        assert opposite.alpha() == pytest.approx(first.alpha(), abs=2)
        assert opposite.blue() > opposite.red()

        font = QtGui.QFont("Arial")
        assert not _font_omissions(font, ["\u00c5 x\u00b2"])
        assert _font_omissions(font, ["\U0010ffff"]) == ["\U0010ffff"]
        assert rgba.text("Molevia font substitutions") == " / ".join(_font_omissions(font, [example]))
        assert not rgba.text("Molevia font substitutions")
    finally:
        view.close()
        app.processEvents()
