from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from tests.qt_test_utils import make_qt_app


def _write_hydrate(path: Path, block="hydrate"):
    path.write_text(f"""data_{block}
_cell_length_a 12
_cell_length_b 12
_cell_length_c 12
_space_group_name_H-M_alt 'P 1'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 C 0.1 0.2 0.3
C2 C 0.22 0.2 0.3
Ow O 0.5 0.5 0.5
Hw1 H 0.58 0.5 0.5
Hw2 H 0.48 0.58 0.5
""", encoding="utf-8")


def test_component_role_dialog_and_recipe_keep_host_and_water_distinct(tmp_path):
    app = make_qt_app(require_vtk=True)
    from PySide6 import QtCore, QtTest, QtWidgets
    from molecule_editor.crystal.component_roles import effective_component_roles
    from molecule_editor.gui.main_window import MainWindow

    source = tmp_path / "hydrate.cif"
    target = tmp_path / "target.cif"
    _write_hydrate(source)
    _write_hydrate(target, "target")
    window = MainWindow()
    try:
        window.open_paths([str(source)], asynchronous=False)
        window.apply_crystal_figure_preset("packing")
        molecule = window.view.molecule
        atoms, bonds = deepcopy(molecule.atoms), deepcopy(molecule.bonds)
        by_label = {row["label"]: index for index, row in enumerate(molecule.metadata["crystal_instances"])}
        oxygen = by_label["Ow"]
        water_component = molecule.metadata["crystal_component_ids"][oxygen]
        window.view._set_selected_atoms([oxygen])

        def choose_water_role():
            dialog = app.activeModalWidget()
            component = dialog.findChild(QtWidgets.QComboBox, "crystal_role_component")
            assert component.currentData() == water_component
            role = dialog.findChild(QtWidgets.QComboBox, "crystal_role_name")
            role.setCurrentIndex(role.findData("water"))
            name = dialog.findChild(QtWidgets.QLineEdit, "crystal_role_label")
            QtTest.QTest.keyClicks(name, "Hydrate water")
            style = dialog.findChild(QtWidgets.QComboBox, "crystal_role_style")
            style.setCurrentIndex(style.findData("VDW"))
            visible = dialog.findChild(QtWidgets.QCheckBox, "crystal_role_visible")
            visible.setFocus()
            QtTest.QTest.keyClick(visible, QtCore.Qt.Key_Space)
            dialog.accept()

        QtCore.QTimer.singleShot(0, choose_water_role)
        window.show_crystal_component_roles_dialog()
        presentation = window.view.crystal_figure_presentation
        assert oxygen not in presentation.visible
        assert {by_label["C1"], by_label["C2"]} <= presentation.visible
        state = molecule.metadata["crystal_figure_state"]
        assert effective_component_roles(molecule, state)[water_component]["role"] == "water"
        assert molecule.atoms == atoms and molecule.bonds == bonds
        recipe = window.capture_current_crystal_recipe()
        window.undo_action.trigger()
        assert oxygen in window.view.crystal_figure_presentation.visible
        assert window.apply_crystal_figure_recipe(recipe).ok
        assert oxygen not in window.view.crystal_figure_presentation.visible

        window.open_paths([str(target)], asynchronous=False)
        assert window.apply_crystal_figure_recipe(recipe).ok
        other = window.view.molecule
        other_by_label = {row["label"]: index for index, row in enumerate(other.metadata["crystal_instances"])}
        assert other_by_label["Ow"] not in window.view.crystal_figure_presentation.visible
        assert other_by_label["C1"] in window.view.crystal_figure_presentation.visible
        scene = window.save_crystal_scene_to_path(tmp_path / "roles")
        window.open_paths([str(scene)], asynchronous=False)
        assert window.view.molecule.metadata["crystal_figure_state"]["component_roles"][0]["label"] == "Hydrate water"
        assert other_by_label["Ow"] not in window.view.crystal_figure_presentation.visible
    finally:
        window.close()


def test_recipe_batch_uses_publication_renderer_and_preserves_live_view(tmp_path):
    app = make_qt_app(require_vtk=True)
    if app.platformName() != "windows":
        pytest.skip("Requires the Windows rendering platform")
    from PySide6 import QtGui, QtTest
    from molecule_editor.crystal.figure_recipe import run_recipe_batch
    from molecule_editor.gui.main_window import MainWindow

    path = tmp_path / "hydrate.cif"
    _write_hydrate(path)
    window = MainWindow()
    try:
        window.resize(1200, 800)
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        window.open_paths([str(path)], asynchronous=False)
        window.apply_crystal_figure_preset("molecule")
        molecule = window.view.molecule
        original_camera = window.view.camera_state()
        original_state = deepcopy(molecule.metadata["crystal_figure_state"])
        recipe = window.capture_current_crystal_recipe()
        recipe["export"] = {"width": 760, "height": 530, "dpi": 300, "view_axis": None,
                            "transparent_background": True}
        result = run_recipe_batch(recipe, [molecule], tmp_path / "batch", window._export_crystal_recipe_target)
        [entry] = result["items"].values()
        assert entry["status"] == "success", entry
        image = QtGui.QImage(str(tmp_path / "batch" / entry["output"]))
        assert (image.width(), image.height()) == (760, 530)
        assert image.pixelColor(0, 0).alpha() == 0
        assert window.view.molecule is molecule
        assert window.view.camera_state() == original_camera
        assert molecule.metadata["crystal_figure_state"] == original_state
        output = tmp_path / "batch" / entry["output"]
        timestamp = output.stat().st_mtime_ns
        repeated = run_recipe_batch(recipe, [molecule], tmp_path / "batch", window._export_crystal_recipe_target)
        assert next(iter(repeated["items"].values()))["status"] == "success"
        assert output.stat().st_mtime_ns == timestamp
    finally:
        window.close()
