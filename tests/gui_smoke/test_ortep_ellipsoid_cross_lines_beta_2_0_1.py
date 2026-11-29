from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6 import QtCore, QtTest, QtWidgets

from molecule_editor.config.constants import ADP_STYLE_LABELS, ADP_STYLES
from tests.qt_test_utils import make_qt_app

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT_DIR = ROOT / "test_calculation_logs/gui_debug/beta_runs/20261115_ortep_ellipsoid_cross_lines_01"


def test_ortep_style_draws_cross_lines_on_ellipsoids_and_removes_them_when_disabled() -> None:
    app = make_qt_app(require_vtk=True)
    from molecule_editor.core.molecule_io import read_cif
    from molecule_editor.gui.crystal.adp_dialogs import show_ellipsoid_settings_dialog
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    assert "ortep" in ADP_STYLES
    assert ADP_STYLE_LABELS["ortep"] == "ORTEP（クロス線）"

    view = VTKMoleculeView()
    view.resize(720, 560)
    view.show()
    settings_window = None
    try:
        QtTest.QTest.qWait(120)
        view.set_molecule(read_cif(str(ROOT / "tests/fixtures/crystal/disorder_adp.cif")))
        view.set_outline_emphasis_enabled(True)
        QtTest.QTest.qWait(100)
        settings_window = QtWidgets.QMainWindow()
        settings_window.view = view
        settings_window._is_crystal_molecule = lambda _molecule: True

        def choose_ortep_style() -> None:
            dialog = QtWidgets.QApplication.activeModalWidget()
            assert dialog is not None
            combo = dialog.findChild(QtWidgets.QComboBox, "crystal_ellipsoid_style_combo")
            assert combo is not None and combo.findData("ortep") >= 0
            combo.setCurrentIndex(combo.findData("ortep"))
            probability_combo = dialog.findChild(QtWidgets.QComboBox, "crystal_ellipsoid_probability_combo")
            assert probability_combo is not None and probability_combo.isEditable()
            probability_combo.setEditText("43")
            dialog.accept()

        QtCore.QTimer.singleShot(60, choose_ortep_style)
        show_ellipsoid_settings_dialog(settings_window)
        assert view.crystal_ellipsoid_style == "ortep"
        assert view.crystal_ellipsoid_probability == 43
        view.set_crystal_ellipsoid_visible(True)
        QtTest.QTest.qWait(180)

        cross_actor = view.crystal_ellipsoid_cross_lines_actor
        assert cross_actor is not None and cross_actor.GetVisibility()
        line_data = cross_actor.GetMapper().GetInput()
        # The fixture contains one non-positive tensor, rendered as a marked
        # fallback sphere without probability cross-hatching.
        assert line_data.GetNumberOfLines() == (len(view.molecule.atoms) - 1) * 3
        assert line_data.GetNumberOfPoints() == line_data.GetNumberOfLines() * 65
        assert cross_actor.GetProperty().GetLighting() == 0
        first_instance = view.molecule.metadata["crystal_instances"][0]
        from molecule_editor.crystal.adp import probability_scale

        eigenvalues, eigenvectors = np.linalg.eigh(np.asarray(first_instance["uij"], dtype=np.float64))
        axes = np.sqrt(eigenvalues) * probability_scale(0.43)
        transform = eigenvectors @ np.diag(axes)
        center = np.asarray(view.molecule.atoms[0].pos(), dtype=np.float64)
        first_ellipse_points = np.asarray(
            [line_data.GetPoint(point_id) for point_id in range(65)],
            dtype=np.float64,
        )
        normalized_radii = np.linalg.norm(np.linalg.solve(transform, (first_ellipse_points - center).T).T, axis=1)
        assert np.allclose(normalized_radii, 1.006, atol=1.0e-5)

        camera = view.renderer.GetActiveCamera()
        camera_position_before = tuple(camera.GetPosition())
        camera.ParallelProjectionOn()
        camera.SetFocalPoint(0.35, 0.0, 0.0)
        camera.SetPosition(0.35, 0.0, 10.0)
        camera.SetViewUp(0.0, 1.0, 0.0)
        camera.SetParallelScale(1.2)
        view.renderer.ResetCameraClippingRange()
        view._render()
        QtTest.QTest.qWait(100)
        ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        view.capture_qimage(transparent=False, scale=1).save(str(ARTIFACT_DIR / "01_ortep_cross_lines_before_rotation.png"))

        widget = view.vtk_widget
        start = widget.rect().center()
        # Use a native right-drag so the production camera-interaction lifecycle
        # and the VTK silhouette/cross-line actors are exercised together.
        end = start + QtCore.QPoint(56, 34)
        QtTest.QTest.mousePress(widget, QtCore.Qt.MouseButton.RightButton, pos=start)
        QtTest.QTest.qWait(35)
        QtTest.QTest.mouseMove(widget, end, delay=35)
        QtTest.QTest.qWait(35)
        QtTest.QTest.mouseRelease(widget, QtCore.Qt.MouseButton.RightButton, pos=end)
        QtTest.QTest.qWait(420)
        assert tuple(camera.GetPosition()) != camera_position_before
        assert view.crystal_ellipsoid_cross_lines_actor is cross_actor
        assert cross_actor.GetVisibility()
        view.capture_qimage(transparent=False, scale=1).save(str(ARTIFACT_DIR / "02_ortep_cross_lines_after_rotation.png"))

        view.set_crystal_ellipsoid_visible(False)
        QtTest.QTest.qWait(120)
        assert view.crystal_ellipsoid_cross_lines_actor is None
        assert all(actor is not cross_actor for actor in view.crystal_overlay_actors)
        view.set_crystal_ellipsoid_visible(True)
        QtTest.QTest.qWait(120)
        assert view.crystal_ellipsoid_cross_lines_actor is cross_actor
        assert cross_actor.GetVisibility()
        view.set_crystal_ellipsoid_style("solid")
        QtTest.QTest.qWait(120)
        assert view.crystal_ellipsoid_cross_lines_actor is None
        view.capture_qimage(transparent=False, scale=1).save(str(ARTIFACT_DIR / "03_solid_without_cross_lines.png"))
    finally:
        if settings_window is not None:
            settings_window.close()
        view.close()
        QtTest.QTest.qWait(40)
        del app
