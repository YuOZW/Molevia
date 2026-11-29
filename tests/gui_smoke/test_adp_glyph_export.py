import numpy as np
import pytest

from molecule_editor.crystal.publication_export import CrystalFigureExportSettings
from molecule_editor.rendering.crystal_overlay_actors import build_thermal_ellipsoid_actor
from tests.qt_test_utils import make_qt_app
from tests.test_adp_glyph_batching import large_adp_molecule


def test_large_adp_quaternion_glyphs_survive_publication_snapshot(tmp_path):
    app = make_qt_app(require_vtk=True)
    if app.platformName().lower() == "offscreen":
        pytest.skip("This image test requires the Windows rendering platform.")
    from PySide6 import QtTest
    from molecule_editor.gui.crystal_figure_png import write_crystal_figure_png
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    molecule, _ = large_adp_molecule()
    view = VTKMoleculeView()
    view.resize(400, 400)
    view.show()
    try:
        QtTest.QTest.qWaitForWindowExposed(view)
        view.initialize()
        view.set_molecule(molecule)
        actor = build_thermal_ellipsoid_actor(molecule, color_mode="Default", style_mode="solid", probability=50)
        view.renderer.RemoveAllViewProps()
        view.renderer.AddActor(actor)
        camera = view.renderer.GetActiveCamera()
        camera.SetPosition(0, 0, 5)
        camera.SetFocalPoint(0, 0, 0)
        camera.SetViewUp(0, 1, 0)
        camera.ParallelProjectionOn()
        camera.SetParallelScale(1.2)
        view.renderer.ResetCameraClippingRange()
        settings = CrystalFigureExportSettings(width_mm=25.4, height_mm=25.4, dpi=400, margin_mm=0, view_axis=None)
        rotated = write_crystal_figure_png(view, tmp_path / "rotated.png", settings)
        pixels = np.frombuffer(rotated.constBits(), dtype=np.uint8).reshape(400, 400, 4)
        assert np.count_nonzero(pixels[:, :, 3] > 100) > 1000
        orientations = actor.GetMapper().GetInput().GetPointData().GetArray("adp_orientation")
        for index in range(orientations.GetNumberOfTuples()):
            orientations.SetTuple4(index, 1, 0, 0, 0)
        orientations.Modified()
        aligned = write_crystal_figure_png(view, tmp_path / "aligned.png", settings)
        assert rotated != aligned
        assert actor.GetMapper().GetInput().GetNumberOfPoints() == 2501
    finally:
        view.close()
        app.processEvents()
