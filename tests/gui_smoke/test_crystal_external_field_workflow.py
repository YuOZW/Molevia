from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from tests.gui_smoke.test_crystal_comparison_d3 import _fixture
from tests.qt_test_utils import make_qt_app


def _signature(window):
    view = window.view
    layer, = view.molecule.metadata["crystal_external_fields"]
    actor = view._crystal_external_field_actors[layer["id"]]
    assert actor.HasTranslucentPolygonalGeometry()
    assert len(view._crystal_external_field_bars) == 1
    assert len(view.label_items) > 0
    return {"layer": layer, "bounds": actor.GetBounds(), "camera": view.camera_state()}


def _check_image(path, transparent=False):
    from PySide6 import QtGui

    image = QtGui.QImage(str(path))
    assert not image.isNull()
    corner = image.pixelColor(0, 0)
    assert corner.alpha() == (0 if transparent else 255)
    if not transparent:
        assert corner == QtGui.QColor("white")
    colors = [image.pixelColor(image.width() * i // 20, y)
              for i in range(1, 20) for y in range(int(image.height() * .83), image.height() - 5, 2)]
    assert any(max(color.red(), color.green(), color.blue()) - min(color.red(), color.green(), color.blue()) > 70
               and color.alpha() == 255 for color in colors)
    if transparent:
        assert any(0 < image.pixelColor(x, y).alpha() < 250
                   for x in range(30, image.width() - 30, 3) for y in range(30, image.height() * 3 // 4, 3))
    return image


def _verify_native_field(view, target):
    from PySide6 import QtGui
    from molecule_editor.gui.crystal_figure_png import _rgb_capture

    actor, = view._crystal_external_field_actors.values()
    visible = _rgb_capture(view.render_window)
    height, width, _ = visible.shape
    image = QtGui.QImage(visible.data, width, height, visible.strides[0], QtGui.QImage.Format_RGB888)
    assert image.save(str(target), "PNG")
    actor.VisibilityOff()
    try:
        hidden = _rgb_capture(view.render_window)
    finally:
        actor.VisibilityOn()
        view._render()
    change = np.abs(visible.astype(np.int16) - hidden)
    assert np.count_nonzero(change.max(axis=2) > 15) > 1000


def _export_options(transparent=False, save_scene=False):
    from molecule_editor.crystal.publication_export import CrystalFigureExportSettings

    return CrystalFigureExportSettings(
        width=800, height=620, dpi=160, margin_mm=3, view_axis=None,
        transparent_background=transparent, extra={"save_scene": save_scene},
    )


def _verify_restart(directory):
    from PySide6 import QtTest
    from molecule_editor.gui.main_window import MainWindow

    app = make_qt_app(require_vtk=True)
    window = MainWindow()
    directory = Path(directory)
    try:
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        window.open_paths([str(directory / "original.molevia-scene")], asynchronous=False)
        app.processEvents()
        actual = json.loads(json.dumps(_signature(window)))
        expected = json.loads((directory / "expected.json").read_text(encoding="utf-8"))
        for key, value in expected["camera"].items():
            if isinstance(value, (int, float, list)) and not isinstance(value, bool):
                assert actual["camera"][key] == pytest.approx(value)
            else:
                assert actual["camera"][key] == value
        assert actual["layer"] == expected["layer"]
        assert actual["bounds"] == pytest.approx(expected["bounds"])
        for transparent, name in ((False, "restarted-white"), (True, "restarted-transparent")):
            path = directory / f"{name}.png"
            window.export_publication_crystal_figure_to_path(path, _export_options(transparent))
            image = _check_image(path, transparent)
            description = image.text("Molevia external crystal fields")
            assert "e/angstrom^3" in description and "Synthetic calculation" in description
    finally:
        window.close()


def _wait_for_field(window):
    from PySide6 import QtCore

    controller = window._external_field_bridge().controller
    if controller.is_running():
        loop = QtCore.QEventLoop()
        timer = QtCore.QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        controller.idle.connect(loop.quit)
        timer.start(10000)
        loop.exec()
        controller.idle.disconnect(loop.quit)
    assert not controller.is_running()
    return window.view.molecule.metadata["crystal_external_fields"][0]


def test_external_cube_gui_roundtrip_and_common_legend(tmp_path):
    from PySide6 import QtCore, QtTest
    from molecule_editor.crystal.external_field import field_structure_identity
    from molecule_editor.gui.main_window import MainWindow

    app = make_qt_app(require_vtk=True)
    if app.platformName() != "windows":
        pytest.skip("Requires native Windows VTK rendering")
    window = MainWindow()
    try:
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        window.open_paths([str(_fixture(tmp_path / "crystal.cif", 0))], asynchronous=False)
        window.apply_crystal_figure_preset("molecule")
        mol = window.view.molecule
        atoms = [(atom.pos(), atom.symbol) for atom in mol.atoms]
        bonds = [(bond.i, bond.j, bond.order) for bond in mol.bonds]
        cube = tmp_path / "density.cube"
        cube.write_text("Test field\nCartesian density\n0 2 3 3\n-2 4 0 0\n-2 0 4 0\n-2 0 0 4\n"
                        "0 0 0 0 1 1 1 1\n", encoding="utf-8")
        window.import_crystal_external_field(cube, {
            "quantity": "electron_density", "scalar_unit": "e/angstrom^3", "isovalue": .75,
            "opacity": .55, "scalar_range": [0, 1], "target_hash": field_structure_identity(mol)["source_sha256"],
            "provenance": {"method": "Synthetic calculation"},
        })
        layer = _wait_for_field(window)
        camera = window.view.renderer.GetActiveCamera()
        camera.Azimuth(30)
        camera.Elevation(15)
        camera.Zoom(.9)
        camera.OrthogonalizeViewUp()
        window.view.renderer.ResetCameraClippingRange()
        window.view.settle_crystal_figure_rendering()
        assert [(atom.pos(), atom.symbol) for atom in mol.atoms] == atoms
        assert [(bond.i, bond.j, bond.order) for bond in mol.bonds] == bonds
        signature = _signature(window)
        assert signature["bounds"] == pytest.approx([5, 5, 3, 7, 3, 7])
        _verify_native_field(window.view, tmp_path / "native-vtk.png")
        (tmp_path / "expected.json").write_text(json.dumps(signature), encoding="utf-8")
        window.export_publication_crystal_figure_to_path(tmp_path / "original.png", _export_options(save_scene=True))
        _check_image(tmp_path / "original.png")

        dialog = window.show_crystal_comparison()
        assert QtTest.QTest.qWaitForWindowExposed(dialog)
        dialog.add_current()
        dialog._captions[0].setText("Density A")
        window.update_crystal_external_field(layer["id"], {"scalar_range": [-1, 2], "color": [30, 180, 80]})
        _wait_for_field(window)
        dialog.add_current()
        dialog._captions[1].setText("Density B")
        QtTest.QTest.mouseClick(dialog.common_fields, QtCore.Qt.LeftButton)
        assert dialog.common_fields.isChecked()
        assert dialog._field_ranges == {"electron_density [e/angstrom^3]": (-1, 2)}
        colors = []
        for view in dialog._views:
            actor = next(iter(view._crystal_external_field_actors.values()))
            assert view._crystal_external_field_bars == []
            lut = actor.GetMapper().GetLookupTable()
            color = [0.0, 0.0, 0.0]
            lut.GetColor(.75, color)
            colors.append(color)
        assert colors[0] == colors[1]
        assert "density" in dialog._field_legend.toolTip()
        dialog._export = replace(dialog._export, width_mm=160, height_mm=90, dpi=160)
        image = _check_image(dialog.export_png(tmp_path / "comparison.png"))
        assert "外部場の共通凡例" in image.text("Description")
        dialog.load(tmp_path / "comparison.molevia-comparison")
        assert dialog._field_ranges == {"electron_density [e/angstrom^3]": (-1, 2)}
        originals = [view.molecule.metadata["crystal_external_fields"][0]["display"]["scalar_range"] for view in dialog._views]
        assert originals == [[0, 1], [-1, 2]]
        dialog.close()
        restarted = subprocess.run(
            [sys.executable, "-c", "import sys; from tests.gui_smoke.test_crystal_external_field_workflow "
             "import _verify_restart; _verify_restart(sys.argv[1])", str(tmp_path)],
            cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=60,
        )
        assert restarted.returncode == 0, restarted.stdout + restarted.stderr
    finally:
        window.close()
