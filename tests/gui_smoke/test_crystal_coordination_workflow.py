"""Vetted native R30 operations and independent application-process restoration."""

import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from tests.gui_smoke.test_crystal_hirshfeld_workflow import _wait
from tests.qt_test_utils import make_qt_app


_HEADER = """data_coordination
_cell_length_a {a}
_cell_length_b 10
_cell_length_c 10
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
"""


def _sources(directory):
    finite = directory / "tetrahedral.cif"
    finite.write_text(_HEADER.format(a=10) + """Cu1 Cu .5 .5 .5
N1 N .64 .64 .64
N2 N .36 .36 .64
N3 N .36 .64 .36
N4 N .64 .36 .36
""", encoding="utf-8")
    chain = directory / "chain.cif"
    chain.write_text(_HEADER.format(a=4) + """Cu1 Cu .15 .5 .5
N1 N .65 .5 .5
loop_
_geom_bond_atom_site_label_1
_geom_bond_atom_site_label_2
_geom_bond_distance
_geom_bond_site_symmetry_1
_geom_bond_site_symmetry_2
Cu1 N1 2.0 1_555 1_555
Cu1 N1 2.0 1_555 1_455
""", encoding="utf-8")
    return finite, chain


def _layer(window):
    layer, = window.view.molecule.metadata["crystal_analysis_layers"]
    return layer


def _export(window, path, geometry, rank, transparent=False, save_scene=False):
    from PySide6 import QtGui
    from molecule_editor.crystal.publication_export import CrystalFigureExportSettings

    options = CrystalFigureExportSettings(width=890, height=640, dpi=180, margin_mm=3, view_axis=None,
                                          transparent_background=transparent, extra={"save_scene": save_scene})
    window.export_publication_crystal_figure_to_path(path, options)
    image = QtGui.QImage(str(path)).convertToFormat(QtGui.QImage.Format_RGBA8888)
    assert (image.width(), image.height()) == (890, 640)
    assert image.pixelColor(0, 0).alpha() == (0 if transparent else 255)
    caption = image.text("Molevia crystal analyses caption")
    assert caption == path.with_suffix(".txt").read_text(encoding="utf-8")
    assert geometry in caption and (f"{rank}次元周期網目" if rank else "有限クラスタ") in caption
    pixels = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(640, 890, 4).astype(int)
    interior = pixels[55:510, 50:840, :3]
    if rank:
        colored = interior[:, :, 1] - interior[:, :, 0] > 30
    else:
        colored = interior[:, :, 2] - interior[:, :, 1] > 40
    assert np.count_nonzero(colored) > 20


def _restart(directory):
    from PySide6 import QtTest
    from molecule_editor.gui.main_window import MainWindow

    app = make_qt_app(require_vtk=True)
    directory = Path(directory)
    states = json.loads((directory / "expected.json").read_text(encoding="utf-8"))
    window = MainWindow()
    try:
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        for label, expected in states.items():
            window.open_paths([str(directory / f"{label}.molevia-scene")], asynchronous=False)
            app.processEvents()
            assert _layer(window) == expected["layer"]
            for key, value in expected["camera"].items():
                actual = window.view.camera_state()[key]
                if isinstance(value, (int, float, list)) and not isinstance(value, bool):
                    assert actual == pytest.approx(value)
                else:
                    assert actual == value
            _export(window, directory / f"{label}-white.png", expected["geometry"], expected["rank"])
            _export(window, directory / f"{label}-transparent.png", expected["geometry"], expected["rank"], True)
    finally:
        window.close()


def test_coordination_native_polyhedron_network_and_restart(tmp_path):
    from PySide6 import QtCore, QtGui, QtTest, QtWidgets
    from molecule_editor.gui.main_window import MainWindow

    app = make_qt_app(require_vtk=True)
    if app.platformName() != "windows":
        pytest.skip("Requires Windows native VTK rendering")
    window = MainWindow()
    try:
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        states = {}
        for source, count, geometry, rank in zip(_sources(tmp_path), (4, 2), ("polyhedron", "linear"), (0, 1), strict=True):
            window.open_paths([str(source)], asynchronous=False)
            molecule = window.view.molecule
            original = [atom.pos() for atom in molecule.atoms]
            window.view._set_selected_atoms(list(range(len(molecule.atoms))) if not rank else [0], emit=True)

            def confirm_options():
                dialog = QtWidgets.QApplication.activeModalWidget()
                dialog.findChild(QtWidgets.QSpinBox, "coordination_cells").setValue(rank)
                QtTest.QTest.mouseClick(dialog.findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.Ok),
                                        QtCore.Qt.LeftButton)

            QtCore.QTimer.singleShot(0, confirm_options)
            next(action for action in window.findChildren(QtGui.QAction) if action.text() == "配位多面体・網目を作る...").trigger()
            _wait(window._crystal_analysis_controller())
            layer = _layer(window)
            center, = layer["centers"]
            assert center["geometry"] == geometry and center["coordination_number"] == count
            assert max(item["dimension"] for item in layer["network"]["components"]) == rank
            if rank:
                assert layer["network"]["display_edges"]
                assert any(any(edge["cell_shift"]) for edge in layer["network"]["edges"])
                assert all("cif_reported" in item["evidence"] for item in center["ligands"])
            else:
                assert len(center["mesh"]["triangles"]) == 4

                def update_ligand(state):
                    dialog = QtWidgets.QApplication.activeModalWidget()
                    items = dialog.findChild(QtWidgets.QListWidget, "coordination_ligands")
                    item = next(items.item(index) for index in range(items.count())
                                if items.item(index).text().startswith("N1 "))
                    item.setCheckState(state)
                    QtTest.QTest.mouseClick(dialog.findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.Ok),
                                            QtCore.Qt.LeftButton)

                for state, expected in ((QtCore.Qt.Unchecked, 3), (QtCore.Qt.Checked, 4)):
                    QtCore.QTimer.singleShot(0, lambda state=state: update_ligand(state))
                    window.show_crystal_coordination_dialog()
                    _wait(window._crystal_analysis_controller())
                    assert _layer(window)["id"] == layer["id"]
                    assert _layer(window)["centers"][0]["coordination_number"] == expected
                layer = _layer(window)
            assert [atom.pos() for atom in molecule.atoms] == original
            camera = window.view.renderer.GetActiveCamera()
            camera.Azimuth(22)
            camera.Elevation(17)
            camera.OrthogonalizeViewUp()
            window.view.renderer.ResetCameraClippingRange()
            _export(window, tmp_path / f"{source.stem}.png", geometry, rank, save_scene=True)
            states[source.stem] = {"layer": layer, "camera": window.view.camera_state(), "geometry": geometry, "rank": rank}
            source.rename(source.with_name(f"{source.stem}-relocated.cif"))
        (tmp_path / "expected.json").write_text(json.dumps(states), encoding="utf-8")
        restarted = subprocess.run(
            [sys.executable, "-c", "import sys; from tests.gui_smoke.test_crystal_coordination_workflow import _restart; "
             "_restart(sys.argv[1])", str(tmp_path)],
            cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=75,
        )
        assert restarted.returncode == 0, restarted.stdout + restarted.stderr
    finally:
        window.close()
