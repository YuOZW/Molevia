"""R29 on a native Windows CIF view, including portable scene recovery."""

import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from tests.gui_smoke.test_crystal_hirshfeld_workflow import _wait
from tests.qt_test_utils import make_qt_app


def _layer(window):
    layer, = window.view.molecule.metadata["crystal_analysis_layers"]
    return layer


def _export(window, path, transparent=False, save_scene=False):
    from PySide6 import QtGui
    from molecule_editor.crystal.publication_export import CrystalFigureExportSettings

    settings = CrystalFigureExportSettings(width=820, height=670, dpi=180, margin_mm=3, view_axis=None,
                                           transparent_background=transparent, extra={"save_scene": save_scene})
    window.export_publication_crystal_figure_to_path(path, settings)
    image = QtGui.QImage(str(path)).convertToFormat(QtGui.QImage.Format_RGBA8888)
    assert (image.width(), image.height()) == (820, 670)
    assert image.pixelColor(0, 0).alpha() == (0 if transparent else 255)
    caption = image.text("Molevia crystal analyses caption")
    assert caption == path.with_suffix(".txt").read_text(encoding="utf-8")
    assert "プローブ中心空隙" in caption and "3次元" in caption and "セル体積 512 Å³" in caption
    pixels = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(670, 820, 4).astype(int)
    crystal = pixels[55:460, 40:780]
    assert np.count_nonzero((crystal[:, :, 1] - crystal[:, :, 0]) > 35) > 300


def _restart(directory):
    from PySide6 import QtTest
    from molecule_editor.gui.main_window import MainWindow

    app = make_qt_app(require_vtk=True)
    directory = Path(directory)
    window = MainWindow()
    try:
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        window.open_paths([str(directory / "void.molevia-scene")], asynchronous=False)
        app.processEvents()
        expected = json.loads((directory / "expected.json").read_text(encoding="utf-8"))
        assert _layer(window) == expected["layer"]
        for key, value in expected["camera"].items():
            actual = window.view.camera_state()[key]
            if isinstance(value, (int, float, list)) and not isinstance(value, bool):
                assert actual == pytest.approx(value)
            else:
                assert actual == value
        _export(window, directory / "void-white.png")
        _export(window, directory / "void-transparent.png", True)
    finally:
        window.close()


def test_void_native_component_and_restart(tmp_path):
    from PySide6 import QtCore, QtGui, QtTest, QtWidgets
    from molecule_editor.gui.main_window import MainWindow

    app = make_qt_app(require_vtk=True)
    if app.platformName() != "windows":
        pytest.skip("Requires Windows native VTK rendering")
    source = tmp_path / "cubic.cif"
    source.write_text("""data_periodic_void
_cell_length_a 8
_cell_length_b 8
_cell_length_c 8
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P 1'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 C .5 .5 .5
""", encoding="utf-8")
    window = MainWindow()
    try:
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        window.open_paths([str(source)], asynchronous=False)
        molecule = window.view.molecule
        original = [atom.pos() for atom in molecule.atoms]
        window.view._set_selected_atoms([0], emit=True)

        def configure():
            dialog = QtWidgets.QApplication.activeModalWidget()
            dialog.findChild(QtWidgets.QSpinBox, "void_grid_resolution").setValue(16)
            dialog.findChild(QtWidgets.QDoubleSpinBox, "void_probe_radius").setValue(.6)
            excluded = dialog.findChild(QtWidgets.QCheckBox, "void_exclude_selected")
            assert excluded.isEnabled() and not excluded.isChecked()
            QtTest.QTest.mouseClick(dialog.findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.Ok),
                                    QtCore.Qt.LeftButton)

        QtCore.QTimer.singleShot(0, configure)
        next(action for action in window.findChildren(QtGui.QAction) if action.text() == "空隙・チャネルを計算...").trigger()
        _wait(window._crystal_analysis_controller())
        layer = _layer(window)
        points = (np.arange(16) + .5) / 2 - 4
        distances2 = sum(grid * grid for grid in np.meshgrid(points, points, points, indexing="ij"))
        radius = layer["settings"]["vdw_radii"]["values"]["C"] + .6
        assert layer["void_fraction"] == pytest.approx(np.count_nonzero(distances2 > radius**2) / 16**3)
        component, = layer["components"]
        assert component["dimension"] == 3
        assert any(actor.GetMapper().GetInput().GetNumberOfCells() > 0
                   for actor in window.view._crystal_analysis_actors[layer["id"]])

        def select_component():
            dialog = QtWidgets.QApplication.activeModalWidget()
            combo = dialog.findChild(QtWidgets.QComboBox, "void_component")
            combo.setCurrentIndex(combo.findData(component["id"]))
            QtTest.QTest.mouseClick(dialog.findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.Ok),
                                    QtCore.Qt.LeftButton)

        QtCore.QTimer.singleShot(0, select_component)
        window.show_crystal_void_dialog()
        _wait(window._crystal_analysis_controller())
        layer = _layer(window)
        assert layer["settings"]["selected_component"] == component["id"]
        assert layer["mesh_component"] == component["id"]
        assert [atom.pos() for atom in molecule.atoms] == original
        camera = window.view.renderer.GetActiveCamera()
        camera.Azimuth(24)
        camera.Elevation(18)
        camera.OrthogonalizeViewUp()
        window.view.renderer.ResetCameraClippingRange()
        _export(window, tmp_path / "void.png", save_scene=True)
        (tmp_path / "expected.json").write_text(json.dumps({"layer": layer, "camera": window.view.camera_state()}), encoding="utf-8")
        source.rename(tmp_path / "relocated.cif")
        restarted = subprocess.run(
            [sys.executable, "-c", "import sys; from tests.gui_smoke.test_crystal_void_workflow import _restart; "
             "_restart(sys.argv[1])", str(tmp_path)],
            cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=75,
        )
        assert restarted.returncode == 0, restarted.stdout + restarted.stderr
    finally:
        window.close()
