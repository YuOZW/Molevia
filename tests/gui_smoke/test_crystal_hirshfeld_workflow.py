"""Exercise R27 through the native Windows renderer and a new process."""

import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pytest

from tests.qt_test_utils import make_qt_app
from tests.test_crystal_hirshfeld_reference import FIXTURES


def _get_layer(window):
    layer, = window.view.molecule.metadata["crystal_external_fields"]
    assert layer["hirshfeld"]["status"] == "verified", layer["hirshfeld"]["diagnostics"]
    return layer


def _wait(controller):
    from PySide6 import QtCore

    if controller.is_running():
        loop = QtCore.QEventLoop()
        timer = QtCore.QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        controller.idle.connect(loop.quit)
        timer.start(15000)
        loop.exec()
        controller.idle.disconnect(loop.quit)
    assert not controller.is_running()


def _export_settings(transparent, save_scene):
    from molecule_editor.crystal.publication_export import CrystalFigureExportSettings

    return CrystalFigureExportSettings(width=1120, height=670, dpi=180, margin_mm=3, view_axis=None,
                                      transparent_background=transparent, extra={"save_scene": save_scene})


def _check_png(path, transparent):
    from PySide6 import QtGui

    image = QtGui.QImage(str(path)).convertToFormat(QtGui.QImage.Format_RGBA8888)
    assert (image.width(), image.height()) == (1120, 670)
    corner = image.pixelColor(0, 0)
    assert corner.alpha() == (0 if transparent else 255)
    if not transparent:
        assert corner == QtGui.QColor("white")
    caption = image.text("Molevia Hirshfeld caption")
    assert caption == path.with_suffix(".txt").read_text(encoding="utf-8")
    assert "OCC" in caption and "解像度 0.3 Å" in caption and "Å²" in caption and "内側→外側" in caption
    pixels = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(670, 1120, 4)
    surface = pixels[95:500, 40:510, :3].astype(int)
    plot = pixels[125:475, 665:1060, :3].astype(int)
    assert np.count_nonzero(np.ptp(surface, axis=2) > 45) > 200
    assert np.count_nonzero((plot[:, :, 0] > plot[:, :, 1] + 45)) > 10
    grey = np.ptp(plot, axis=2) <= 2
    assert np.count_nonzero(grey & (plot[:, :, 0] > 150) & (plot[:, :, 0] < 230)) > 300


def _fresh_process(directory):
    from PySide6 import QtTest
    from molecule_editor.gui.main_window import MainWindow

    app = make_qt_app(require_vtk=True)
    directory = Path(directory)
    window = MainWindow()
    try:
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        window.open_paths([str(directory / "hirshfeld.molevia-scene")], asynchronous=False)
        app.processEvents()
        layer = _get_layer(window)
        expected = json.loads((directory / "expected.json").read_text(encoding="utf-8"))
        assert layer == expected["layer"]
        assert layer["id"] in window.view._crystal_hirshfeld_highlights
        assert any(issue["code"] == "external_source_unavailable"
                   for issue in window.view.molecule.metadata["crystal_scene_issues"])
        actual_camera = window.view.camera_state()
        for field, value in expected["camera"].items():
            if isinstance(value, (int, float, list)) and not isinstance(value, bool):
                assert actual_camera[field] == pytest.approx(value)
            else:
                assert actual_camera[field] == value
        for transparent, name in ((False, "restored-white"), (True, "restored-transparent")):
            target = directory / f"{name}.png"
            window.export_publication_crystal_figure_to_path(target, _export_settings(transparent, False))
            _check_png(target, transparent)
    finally:
        window.close()


def _clickable_surface_point(view, layer_id):
    from PySide6 import QtCore
    from molecule_editor.gui.crystal_external_field_view import pick_hirshfeld_triangle

    view.settle_crystal_figure_rendering()
    width, height = view.render_window.GetSize()
    for offset in (0, -10, 10, -24, 24, -42, 42):
        x, y = width // 2 + offset, height // 2
        triangle = pick_hirshfeld_triangle(view, layer_id, x, y)
        if triangle is not None:
            qx, qy = view._display_to_qt(x, y)
            return QtCore.QPoint(round(qx), round(qy)), triangle
    raise AssertionError("No surface triangle could be picked near the focal point.")


def test_native_hirshfeld_selection_and_fresh_process_export(tmp_path, monkeypatch):
    from PySide6 import QtCore, QtGui, QtTest
    from molecule_editor.gui.crystal import external_field_actions
    from molecule_editor.gui.main_window import MainWindow

    app = make_qt_app(require_vtk=True)
    if app.platformName() != "windows":
        pytest.skip("Requires Windows native VTK rendering")
    source = tmp_path / "source.vtp"
    shutil.copyfile(FIXTURES / "acetic_0.3.vtp", source)
    window = MainWindow()
    try:
        window.resize(1130, 805)
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        window.open_paths([str(FIXTURES / "acetic_acid.cif")], asynchronous=False)
        molecule = window.view.molecule
        target = [index for index, item in enumerate(molecule.metadata["crystal_instances"])
                  if item["symop_index"] == 0 and list(item["cell_shift"]) == [0, 0, 0]]
        assert len(target) == 8
        window.view._set_selected_atoms(target, emit=True)
        monkeypatch.setattr(external_field_actions, "get_open_file_name", lambda *_a, **_kw: (str(source), ""))
        action = next(item for item in window.findChildren(QtGui.QAction) if item.text() == "Hirshfeld表面を開く...")
        action.trigger()
        _wait(window._external_field_bridge().controller)
        layer = _get_layer(window)
        analysis = layer["hirshfeld"]
        dialog = window._crystal_hirshfeld_dialog
        assert QtTest.QTest.qWaitForWindowExposed(dialog)
        owner = max(range(len(analysis["fingerprint"]["pairs"])),
                    key=lambda index: analysis["fingerprint"]["pairs"][index]["area"])
        pair = analysis["fingerprint"]["pairs"][owner]
        pair_cell = dialog.pairs.visualItemRect(dialog.pairs.item(owner, 0)).center()
        QtTest.QTest.mouseClick(dialog.pairs.viewport(), QtCore.Qt.LeftButton, pos=pair_cell)
        assert analysis["selection"]["pair"] == [pair["inside"], pair["outside"]]
        actor = window.view._crystal_hirshfeld_highlights[layer["id"]]
        assert actor.GetMapper().GetInput().GetNumberOfCells() == len(analysis["selection"]["triangles"])
        histogram = np.asarray(analysis["fingerprint"]["area"])
        i, e = map(int, np.unravel_index(histogram.argmax(), histogram.shape))
        QtTest.QTest.mouseClick(dialog.plot, QtCore.Qt.LeftButton, pos=dialog.plot.bin_rect(i, e).center().toPoint())
        assert analysis["selection"]["bins"] == [[i, e]] and analysis["selection"]["triangles"]
        QtTest.QTest.mouseClick(dialog.pick_surface, QtCore.Qt.LeftButton)
        assert dialog.pick_surface.isChecked()
        position, face = _clickable_surface_point(window.view, layer["id"])
        QtTest.QTest.mouseClick(window.view.vtk_widget, QtCore.Qt.LeftButton, pos=position)
        app.processEvents()
        assert analysis["selection"]["triangles"] == [face]
        assert analysis["selection"]["bins"] == [analysis["triangle_properties"]["bin_indices"][face]]
        assert window.view.selected_atoms == target
        dialog.close()
        window.view.clear_selection()
        original = tmp_path / "hirshfeld.png"
        window.export_publication_crystal_figure_to_path(original, _export_settings(False, True))
        _check_png(original, False)
        (tmp_path / "expected.json").write_text(json.dumps({"layer": layer, "camera": window.view.camera_state()}), encoding="utf-8")
        source.rename(tmp_path / "relocated.vtp")
        restarted = subprocess.run(
            [sys.executable, "-c", "import sys; from tests.gui_smoke.test_crystal_hirshfeld_workflow import "
             "_fresh_process; _fresh_process(sys.argv[1])", str(tmp_path)],
            cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=75,
        )
        assert restarted.returncode == 0, restarted.stdout + restarted.stderr
    finally:
        window.close()
