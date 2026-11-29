"""Native R28 import, rendering, comparison and publication checks."""

from dataclasses import replace
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pytest

from tests.gui_smoke.test_crystal_hirshfeld_workflow import _wait
from tests.qt_test_utils import make_qt_app
from tests.test_crystal_energy_reference import FIXTURES


def _energy_layer(window):
    layer, = window.view.molecule.metadata["crystal_analysis_layers"]
    return layer


def _export(window, path, transparent, save_scene):
    from PySide6 import QtGui
    from molecule_editor.crystal.publication_export import CrystalFigureExportSettings

    settings = CrystalFigureExportSettings(width=900, height=680, dpi=180, margin_mm=3, view_axis=None,
                                           transparent_background=transparent, extra={"save_scene": save_scene})
    window.export_publication_crystal_figure_to_path(path, settings)
    image = QtGui.QImage(str(path)).convertToFormat(QtGui.QImage.Format_RGBA8888)
    assert (image.width(), image.height()) == (900, 680)
    assert image.pixelColor(0, 0).alpha() == (0 if transparent else 255)
    caption = image.text("Molevia crystal analyses caption")
    assert caption == path.with_suffix(".txt").read_text(encoding="utf-8")
    assert "CE-HF" in caption and "kJ/mol" in caption
    pixels = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(680, 900, 4)
    assert np.count_nonzero(np.ptp(pixels[65:500, 30:870, :3].astype(int), axis=2) > 65) > 300


def _actual_cylinder_radii(view, layer_id):
    values = []
    for actor in view._crystal_analysis_actors[layer_id]:
        tube = actor.GetMapper().GetInputConnection(0, 0).GetProducer()
        tube.Update()
        assert tube.GetOutput().GetNumberOfCells() > 0
        data = tube.GetInput()
        radii = data.GetPointData().GetScalars()
        values.extend(radii.GetValue(index) for index in range(0, radii.GetNumberOfTuples(), 2))
    return sorted(values)


def _restart(directory):
    from PySide6 import QtTest
    from molecule_editor.gui.main_window import MainWindow

    app = make_qt_app(require_vtk=True)
    directory = Path(directory)
    window = MainWindow()
    try:
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        window.open_paths([str(directory / "energy.molevia-scene")], asynchronous=False)
        app.processEvents()
        state = json.loads((directory / "expected.json").read_text(encoding="utf-8"))
        layer = _energy_layer(window)
        assert layer == state["layer"]
        for key, value in state["camera"].items():
            if isinstance(value, (int, float, list)) and not isinstance(value, bool):
                assert window.view.camera_state()[key] == pytest.approx(value)
            else:
                assert window.view.camera_state()[key] == value
        assert any(issue["code"] == "energy_source_unavailable"
                   for issue in window.view.molecule.metadata["crystal_scene_issues"])
        _export(window, directory / "energy-white.png", False, False)
        _export(window, directory / "energy-transparent.png", True, False)
    finally:
        window.close()


def test_energy_native_comparison_and_restart(tmp_path, monkeypatch):
    from PySide6 import QtCore, QtGui, QtTest, QtWidgets
    from molecule_editor.gui.crystal import analysis_actions
    from molecule_editor.gui.main_window import MainWindow

    app = make_qt_app(require_vtk=True)
    if app.platformName() != "windows":
        pytest.skip("Requires Windows native VTK rendering")
    source = tmp_path / "acetic.energy.json"
    shutil.copyfile(FIXTURES / "acetic_ce_hf.energy.json", source)
    window = MainWindow()
    try:
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        window.open_paths([str(FIXTURES / "acetic_acid.cif")], asynchronous=False)
        monkeypatch.setattr(analysis_actions, "get_open_file_name", lambda *_a, **_kw: (str(source), ""))
        next(action for action in window.findChildren(QtGui.QAction) if action.text() == "外部エネルギーを開く...").trigger()
        _wait(window._crystal_analysis_controller())
        layer = _energy_layer(window)
        assert not layer["issues"]
        assert len(_actual_cylinder_radii(window.view, layer["id"])) == 7
        duplicate = next(index for index, pair in enumerate(layer["pairs"])
                         if pair["duplicate_of"] == layer["pairs"][0]["id"])

        def set_energy_options():
            dialog = QtWidgets.QApplication.activeModalWidget()
            dialog.findChild(QtWidgets.QDoubleSpinBox, "energy_radius_scale").setValue(.01)
            dialog.findChild(QtWidgets.QDoubleSpinBox, "energy_threshold").setValue(8.0)
            dialog.findChild(QtWidgets.QTableView, "energy_pairs").selectRow(duplicate)
            buttons = dialog.findChild(QtWidgets.QDialogButtonBox)
            QtTest.QTest.mouseClick(buttons.button(QtWidgets.QDialogButtonBox.Ok), QtCore.Qt.LeftButton)

        comparison = window.show_crystal_comparison()
        assert QtTest.QTest.qWaitForWindowExposed(comparison)
        comparison.add_current()
        QtCore.QTimer.singleShot(0, set_energy_options)
        window.show_crystal_energy_dialog()
        layer = _energy_layer(window)
        assert layer["settings"]["radius_scale"] == .01
        assert layer["settings"]["selected_pair"] == layer["pairs"][duplicate]["id"]
        assert any(actor.GetProperty().GetColor() == pytest.approx((.95, .65, .10))
                   for actor in window.view._crystal_analysis_actors[layer["id"]])
        assert max(_actual_cylinder_radii(window.view, layer["id"])) == pytest.approx(.4326105348)
        # Keep thresholds equal for pairwise radius comparison while differing in local scale.
        second = {**layer, "settings": {**layer["settings"], "threshold": 0}}
        window._commit_crystal_analysis(window.view.molecule, second)
        comparison.add_current()
        QtTest.QTest.mouseClick(comparison.common_fields, QtCore.Qt.LeftButton)
        assert comparison._energy_scales == {"total [kJ/mol]": .01}
        first_radii, second_radii = [_actual_cylinder_radii(view, layer["id"]) for view in comparison._views]
        assert first_radii == pytest.approx(second_radii)
        comparison._export = replace(comparison._export, width_mm=170, height_mm=104, dpi=170)
        comparison.export_png(tmp_path / "comparison-energy.png")
        comparison.load(tmp_path / "comparison-energy.molevia-comparison")
        assert comparison._energy_scales == {"total [kJ/mol]": .01}
        comparison.close()
        from molecule_editor.gui import crystal_figure_png

        capture = crystal_figure_png._rgb_capture
        original_name = second["name"]

        def change_live_title(render_window):
            second["name"] = "Changed during rendering"
            return capture(render_window)

        with monkeypatch.context() as live:
            live.setattr(crystal_figure_png, "_rgb_capture", change_live_title)
            _export(window, tmp_path / "energy.png", False, True)
        assert "Changed during rendering" not in (tmp_path / "energy.txt").read_text(encoding="utf-8")
        assert second["name"] == "Changed during rendering"
        second["name"] = original_name
        (tmp_path / "expected.json").write_text(json.dumps({"layer": second, "camera": window.view.camera_state()}), encoding="utf-8")
        source.rename(tmp_path / "relocated.energy.json")
        restarted = subprocess.run(
            [sys.executable, "-c", "import sys; from tests.gui_smoke.test_crystal_energy_workflow import _restart; "
             "_restart(sys.argv[1])", str(tmp_path)],
            cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=75,
        )
        assert restarted.returncode == 0, restarted.stdout + restarted.stderr
    finally:
        window.close()
