from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from tests.qt_test_utils import make_qt_app


CIF = Path(__file__).resolve().parents[1] / "fixtures" / "crystal" / "disorder_adp.cif"


def test_crystal_figure_actions_preserve_structure_and_save_scene(tmp_path, monkeypatch):
    app = make_qt_app(require_vtk=True)
    from molecule_editor.gui.main_window import MainWindow
    from PySide6 import QtCore, QtTest, QtWidgets

    window = MainWindow()
    restored = MainWindow()
    try:
        window.open_paths([str(CIF)], asynchronous=False)
        source = window.view.molecule
        original_atoms = list(source.atoms)
        original_bonds = list(source.bonds)
        window.view._set_selected_atoms([0, 1])

        def choose_style():
            dialog = QtWidgets.QApplication.activeModalWidget()
            representation = dialog.findChild(QtWidgets.QComboBox, "crystal_figure_representation")
            representation.setFocus()
            QtTest.QTest.keyClick(representation, QtCore.Qt.Key_Down)
            QtTest.QTest.keyClick(representation, QtCore.Qt.Key_Down)
            assert representation.currentData() == "Line"
            dialog.accept()

        QtCore.QTimer.singleShot(0, choose_style)
        window.show_crystal_figure_style_dialog()
        assert window.view.crystal_figure_presentation.styles == {0: "Line", 1: "Line"}
        window.add_crystal_figure_measurement()
        measurement = source.metadata["crystal_figure_state"]["measurements"][0]
        assert measurement["kind"] == "distance"
        assert measurement["value"] > 0
        window._change_crystal_figure_visibility("hide")
        assert 0 not in window.view.crystal_figure_presentation.visible
        assert 1 not in window.view.crystal_figure_presentation.visible
        window.undo_action.trigger()
        assert {0, 1}.issubset(window.view.crystal_figure_presentation.visible)
        assert source.atoms == original_atoms and source.bonds == original_bonds

        camera = window.view.camera_state()
        monkeypatch.setattr("molecule_editor.gui.main_window_export_actions.get_save_file_name", lambda *a, **k: (str(tmp_path / "figure"), ""))
        window.save_crystal_scene_action.trigger()
        path = tmp_path / "figure.molevia-scene"
        assert path.exists()
        restored.open_paths([str(path)], asynchronous=False)
        app.processEvents()
        mol = restored.view.molecule
        assert mol is not None
        assert mol.read_only and len(mol.atoms) == len(original_atoms)
        assert mol.metadata["crystal_figure_state"] == source.metadata["crystal_figure_state"]
        assert restored.view.crystal_figure_presentation.styles == {0: "Line", 1: "Line"}
        assert restored.view.camera_state()["position"] == pytest.approx(camera["position"])
        assert restored.view.camera_state()["parallel_scale"] == pytest.approx(camera["parallel_scale"])
        restored._set_color_mode("Monochrome")
        restored._display_molecule_from_tree(mol, reset_camera=False)
        assert restored.view.color_mode == "Monochrome"

        from molecule_editor.core.models import Atom, Bond
        from molecule_editor.crystal.scene_storage import read_crystal_scene

        window.extract_displayed_crystal_as_molecule()
        edited = window.view.molecule
        edited.atoms.append(Atom("H", 1.0, 2.0, 3.0))
        edited.bonds.append(Bond(0, len(edited.atoms) - 1, 1, provenance="user_override"))
        monkeypatch.setattr("molecule_editor.gui.main_window_export_actions.get_save_file_name", lambda *a, **k: (str(tmp_path / "editable"), ""))
        assert window.save_crystal_scene_action.isEnabled()
        window.save_crystal_scene_action.trigger()
        loaded = read_crystal_scene(tmp_path / "editable.molevia-scene")
        assert not loaded.read_only
        assert loaded.atoms[-1].pos() == pytest.approx((1, 2, 3))
        assert loaded.bonds[-1].provenance == "user_override"
        assert loaded.metadata["crystal_extraction_origin"]["source_sha256"]
    finally:
        restored.close()
        window.close()


def test_molecule_figure_alt_drag_and_export_scene_share_snapshot(tmp_path, monkeypatch):
    app = make_qt_app(require_vtk=True)
    if app.platformName() != "windows":
        pytest.skip("Requires the Windows Qt platform and VTK rendering")
    from molecule_editor.crystal.scene_storage import read_crystal_scene
    from molecule_editor.gui import crystal_figure_png
    from molecule_editor.gui.main_window import MainWindow
    from PySide6 import QtCore, QtGui, QtTest, QtWidgets

    window = MainWindow()
    try:
        window.resize(1300, 900)
        window.open_paths([str(CIF)], asynchronous=False)
        window.show()
        QtTest.QTest.qWaitForWindowExposed(window)
        previous_camera = window.view.camera_state()
        previous_mode = window.view.molecule.metadata["crystal_display_mode"]
        window.apply_crystal_figure_preset("molecule")
        window.undo_action.trigger()
        assert window.view.camera_state()["position"] == pytest.approx(previous_camera["position"])
        assert window.view.molecule.metadata["crystal_display_mode"] == previous_mode
        window.redo_action.trigger()
        window.view._render(immediate=True)
        view = window.view
        widget = view.vtk_widget
        width, height = view.render_window.GetSize()
        item = next(label for label in view.label_items if label.actor.GetVisibility())
        x, y = item.actor.GetPosition()
        start = QtCore.QPoint(round(x * widget.width() / width), round((height - y) * widget.height() / height))
        end = start + QtCore.QPoint(18, 15)
        QtTest.QTest.mousePress(widget, QtCore.Qt.LeftButton, QtCore.Qt.AltModifier, start)
        QtTest.QTest.mouseMove(widget, end)
        QtTest.QTest.mouseRelease(widget, QtCore.Qt.LeftButton, QtCore.Qt.AltModifier, end)
        saved_offsets = view.molecule.metadata["crystal_figure_state"]["label_offsets"]
        assert len(saved_offsets) == 1

        camera = view.camera_state()
        target = tmp_path / "publication.png"
        plan = window.export_publication_crystal_figure_to_path(target)
        image = QtGui.QImage(str(target))
        assert not image.isNull() and image.width() == plan.width == 2079
        assert image.pixelColor(0, 0).alpha() == 0
        scene = read_crystal_scene(target.with_suffix(".molevia-scene"))
        assert scene.metadata["crystal_figure_state"]["label_offsets"] == saved_offsets
        assert scene.metadata["crystal_scene_camera"]["position"] == list(camera["position"])
        assert scene.metadata["crystal_scene_export"]["height"] == image.height()

        previews = []

        def inspect_preview():
            preview = QtWidgets.QApplication.activeModalWidget()
            label = preview.findChild(QtWidgets.QLabel, "crystal_figure_png_preview_image")
            previews.append(label.pixmap().size() if label and label.pixmap() else None)
            preview.reject()

        def open_preview():
            settings = QtWidgets.QApplication.activeModalWidget()
            button = settings.findChild(QtWidgets.QPushButton, "crystal_figure_png_preview_button")
            if button is not None:
                QtCore.QTimer.singleShot(0, inspect_preview)
                QtTest.QTest.mouseClick(button, QtCore.Qt.LeftButton)
            settings.reject()

        QtCore.QTimer.singleShot(0, open_preview)
        assert window._crystal_figure_png_settings_dialog(scene.metadata["crystal_scene_export"]) is None
        assert previews and previews[0] is not None

        capture = crystal_figure_png._rgb_capture
        moved = False

        def move_live_camera_during_capture(render_window):
            nonlocal moved
            if not moved:
                moved = True
                view.renderer.GetActiveCamera().Azimuth(37)
            return capture(render_window)

        with monkeypatch.context() as patch:
            patch.setattr(crystal_figure_png, "_rgb_capture", move_live_camera_during_capture)
            simultaneous = tmp_path / "during-view-change.png"
            window.export_publication_crystal_figure_to_path(simultaneous)
        assert moved and view.camera_state()["position"] != camera["position"]
        assert QtGui.QImage(str(simultaneous)) == image
        same_view = read_crystal_scene(simultaneous.with_suffix(".molevia-scene"))
        assert same_view.metadata["crystal_scene_camera"]["position"] == list(camera["position"])
        next_target = tmp_path / "new-view.png"
        window.export_publication_crystal_figure_to_path(next_target)
        assert QtGui.QImage(str(next_target)) != image
    finally:
        window.close()


def test_water_oxygen_can_be_emphasized_without_hiding_the_host(tmp_path):
    app = make_qt_app(require_vtk=True)
    from molecule_editor.gui.main_window import MainWindow
    from PySide6 import QtCore, QtTest, QtWidgets

    path = tmp_path / "hydrate.cif"
    path.write_text("""data_hydrate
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
    window = MainWindow()
    try:
        window.open_paths([str(path)], asynchronous=False)
        window.apply_crystal_figure_preset("packing")
        molecule = window.view.molecule
        atoms, bonds = list(molecule.atoms), list(molecule.bonds)
        by_label = {row["label"]: i for i, row in enumerate(molecule.metadata["crystal_instances"])}
        oxygen = by_label["Ow"]

        def save_selection():
            dialog = app.activeModalWidget()
            field = dialog.findChild(QtWidgets.QComboBox, "crystal_selection_field")
            field.setCurrentIndex(field.findData("label"))
            for key, value in (("pattern", "Ow"), ("name", "water oxygen")):
                edit = dialog.findChild(QtWidgets.QLineEdit, f"crystal_selection_{key}")
                QtTest.QTest.keyClicks(edit, value)
            dialog.accept()

        QtCore.QTimer.singleShot(0, save_selection)
        window.select_crystal_atoms_by_condition()
        assert window.view.selected_atoms == [oxygen]

        def choose_space_filling():
            dialog = app.activeModalWidget()
            for name in ("target", "label_mode"):
                scope = dialog.findChild(QtWidgets.QComboBox, f"crystal_figure_{name}")
                scope.setCurrentIndex(scope.findData("named:water oxygen"))
            mode = dialog.findChild(QtWidgets.QComboBox, "crystal_figure_representation")
            mode.setFocus()
            for _ in range(3):
                QtTest.QTest.keyClick(mode, QtCore.Qt.Key_Down)
            dialog.accept()

        QtCore.QTimer.singleShot(0, choose_space_filling)
        window.show_crystal_figure_style_dialog()
        presentation = window.view.crystal_figure_presentation
        assert presentation.styles[oxygen] == "VDW"
        assert {presentation.styles[by_label[name]] for name in ("C1", "C2")} == {"Line"}
        window._change_crystal_figure_visibility("hide")
        assert oxygen not in window.view.crystal_figure_presentation.visible
        assert {by_label["C1"], by_label["C2"]} <= window.view.crystal_figure_presentation.visible
        window.undo_action.trigger()
        assert oxygen in window.view.crystal_figure_presentation.visible
        assert molecule.atoms == atoms and molecule.bonds == bonds
        scene = window.save_crystal_scene_to_path(tmp_path / "hydrate")
        window.open_paths([str(scene)], asynchronous=False)
        assert window.view.crystal_figure_presentation.styles[oxygen] == "VDW"
        assert [item.mapper.GetInput() for item in window.view.label_items] == ["Ow"]
    finally:
        window.close()


def _scene_signature(window):
    view = window.view
    molecule = view.molecule
    presentation = view.crystal_figure_presentation
    return {
        "atoms": [(atom.symbol, atom.pos(), atom.charge) for atom in molecule.atoms],
        "bonds": [(bond.i, bond.j, bond.order, bond.provenance) for bond in molecule.bonds],
        "figure": molecule.metadata["crystal_figure_state"],
        "probability": view.crystal_ellipsoid_probability,
        "camera": view.camera_state(),
        "visible": sorted(presentation.visible),
        "styles": sorted(presentation.styles.items()),
        "contacts": presentation.contacts,
        "cell": bool(view.crystal_cell_actor and view.crystal_cell_actor.GetVisibility()),
        "labels": [item.mapper.GetInput() for item in view.label_items if item.actor.GetVisibility()],
        "legend": [item.mapper.GetInput() for item in view._crystal_legend_labels],
    }


def _verify_reopened_figures(directory):
    from molecule_editor.crystal.publication_export import CrystalFigureExportSettings
    from molecule_editor.gui.main_window import MainWindow
    from PySide6 import QtGui, QtTest

    app = make_qt_app(require_vtk=True)
    assert app.platformName() == "windows"
    directory = Path(directory)
    expected = json.loads((directory / "figures.json").read_text(encoding="utf-8"))
    window = MainWindow()
    try:
        window.resize(1250, 900)
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        for name, signature in expected.items():
            window.open_paths([str(directory / f"{name}.molevia-scene")], asynchronous=False)
            app.processEvents()
            window.view.settle_crystal_figure_rendering()
            actual = json.loads(json.dumps(_scene_signature(window)))
            actual_camera = actual.pop("camera")
            expected_camera = signature.pop("camera")
            assert actual == signature, name
            assert actual_camera.keys() == expected_camera.keys(), name
            for field, value in expected_camera.items():
                if isinstance(value, (int, float, list)) and not isinstance(value, bool):
                    assert actual_camera[field] == pytest.approx(value), (name, field)
                else:
                    assert actual_camera[field] == value, (name, field)
            for background in ("white", "transparent"):
                target = directory / f"{name}-restarted-{background}.png"
                transparent = background == "transparent"
                options = CrystalFigureExportSettings(
                    width=760, height=530, dpi=300, margin_mm=3, view_axis=None,
                    transparent_background=transparent, extra={"save_scene": False},
                )
                window.export_publication_crystal_figure_to_path(target, options)
                image = QtGui.QImage(str(target))
                assert (image.width(), image.height()) == (760, 530), target
                color = image.pixelColor(0, 0)
                assert color.alpha() == (0 if transparent else 255), target
                if not transparent:
                    assert color == QtGui.QColor("white"), target
                assert image.pixelColor(image.width() // 2, image.height() // 2) != color or any(
                    image.pixelColor(x, y) != color
                    for y in range(30, image.height() - 30, 5)
                    for x in range(30, image.width() - 30, 5)
                ), target
    finally:
        window.close()


def test_four_figures_roundtrip_in_a_fresh_application(tmp_path):
    app = make_qt_app(require_vtk=True)
    if app.platformName() != "windows":
        pytest.skip("Requires the Windows Qt platform and VTK rendering")
    from molecule_editor.crystal.publication_export import CrystalFigureExportSettings
    from molecule_editor.gui.main_window import MainWindow
    from PySide6 import QtCore, QtGui, QtTest

    path = tmp_path / "chain.cif"
    path.write_text("""data_chain
_cell_length_a 10
_cell_length_b 11
_cell_length_c 12
_cell_angle_alpha 87
_cell_angle_beta 96
_cell_angle_gamma 92
_space_group_name_H-M_alt 'P 1'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
O1 O 0.1 0.5 0.5
H1 H 0.2 0.5 0.5
O2 O 0.38 0.5 0.5
H2 H 0.48 0.5 0.5
O3 O 0.66 0.5 0.5
H3 H 0.66 0.586 0.5
loop_
_geom_hbond_atom_site_label_D
_geom_hbond_atom_site_label_H
_geom_hbond_atom_site_label_A
_geom_hbond_site_symmetry_A
_geom_hbond_distance_HA
O1 H1 O2 . 1.80
""", encoding="utf-8")
    layer = tmp_path / "layer.cif"
    layer.write_text("""data_layer
_cell_length_a 2.8
_cell_length_b 2.8
_cell_length_c 12
_space_group_name_H-M_alt 'P 1'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
O1 O 0.5 0.5 0.5
H1 H 0.85 0.5 0.5
H2 H 0.5 0.85 0.5
loop_
_geom_hbond_atom_site_label_D
_geom_hbond_atom_site_label_H
_geom_hbond_atom_site_label_A
_geom_hbond_site_symmetry_A
_geom_hbond_distance_HA
O1 H1 O1 1_655 1.82
O1 H2 O1 1_565 1.82
""", encoding="utf-8")
    window = MainWindow()
    signatures = {}
    try:
        window.resize(1250, 900)
        window.show()
        QtTest.QTest.qWaitForWindowExposed(window)
        options = CrystalFigureExportSettings(width=760, height=530, dpi=300, margin_mm=3, view_axis=None)

        def roundtrip(name, *, transparent):
            from dataclasses import replace

            target = tmp_path / f"{name}.png"
            window.export_publication_crystal_figure_to_path(target, replace(options, transparent_background=transparent))
            image = QtGui.QImage(str(target))
            assert not image.isNull()
            assert image.pixelColor(0, 0).alpha() == (0 if transparent else 255)
            if not transparent:
                assert image.pixelColor(0, 0) == QtGui.QColor("white")
            signatures[name] = _scene_signature(window)
            source_camera = window.view.camera_state()
            saved_state = window.view.molecule.metadata["crystal_figure_state"]
            window.open_paths([str(target.with_suffix(".molevia-scene"))], asynchronous=False)
            app.processEvents()
            assert window.view.molecule.metadata["crystal_figure_state"] == saved_state
            assert window.view.camera_state()["position"] == pytest.approx(source_camera["position"])
            reexported = tmp_path / f"{name}-restored.png"
            window.export_publication_crystal_figure_to_path(reexported, replace(options, transparent_background=not transparent, extra={"save_scene": False}))
            restored_image = QtGui.QImage(str(reexported))
            assert not restored_image.isNull()
            assert restored_image.size() == image.size()
            assert restored_image.pixelColor(0, 0).alpha() == (255 if transparent else 0)

        window.open_paths([str(CIF)], asynchronous=False)
        window.apply_crystal_figure_preset("molecule")
        window.view.set_crystal_ellipsoid_probability(30)
        assert "Ellipsoid" in window.view.crystal_figure_presentation.styles.values()
        assert window.view.crystal_ellipsoid_probability == 30
        assert not window.view.crystal_cell_actor.GetVisibility()
        roundtrip("molecule", transparent=True)
        assert signatures["molecule"]["labels"]
        assert not QtGui.QImage(str(tmp_path / "molecule.png")).text("Molevia overlapping labels")

        window.open_paths([str(path)], asynchronous=False)
        window.apply_crystal_figure_preset("packing")
        assert window.view.camera_state()["parallel_projection"] is True
        assert window.view.crystal_cell_actor.GetVisibility()
        assert {label.mapper.GetInput() for label, _ in window.view._crystal_measurement_labels} >= set("0abc")
        width, height = window.view.render_window.GetSize()
        cell = window.view.crystal_cell_actor.GetMapper().GetInput()
        for axis in "acb":
            window.view_crystal_along_axis(axis)
            assert window.view.molecule.metadata["crystal_view_axis"] == axis
            assert window.view.camera_state()["parallel_projection"]
            for index in range(cell.GetNumberOfPoints()):
                x, y, _ = window.view._world_to_display(cell.GetPoint(index))
                assert 0 < x < width and 0 < y < height
        roundtrip("packing", transparent=False)

        def wait_for_generation():
            controller = window._crystal_packing_jobs.controller
            if not controller.is_running():
                return
            loop = QtCore.QEventLoop()
            watchdog = QtCore.QTimer()
            watchdog.setSingleShot(True)
            watchdog.timeout.connect(loop.quit)
            controller.idle.connect(loop.quit)
            try:
                watchdog.start(5000)
                loop.exec()
                assert not controller.is_running()
            finally:
                controller.idle.disconnect(loop.quit)

        def select_site(label):
            records = window.view.molecule.metadata["crystal_instances"]
            row = next(i for i, record in enumerate(records) if record["label"] == label)
            window.view._set_selected_atoms([row])

        select_site("O1")
        window.grow_crystal_figure_contacts(6.0, 1, {"hbond"})
        wait_for_generation()
        dimer = window.view.molecule
        assert len(dimer.atoms) == 4 and len(dimer.bonds) == 2
        dimer_oxygen = {record["label"] for record in dimer.metadata["crystal_instances"] if record["label"].startswith("O")}
        assert dimer_oxygen == {"O1", "O2"}

        select_site("O1")
        window.grow_crystal_figure_contacts(6.0, 2, {"hbond"})
        wait_for_generation()
        presentation = window.view.crystal_figure_presentation
        assert {row["source"] for row in presentation.contacts} >= {"cif_reported", "geometry_candidate"}
        visible_labels = {window.view.molecule.metadata["crystal_instances"][i]["label"] for i in presentation.visible}
        assert {"O1", "O2", "O3", "H1", "H2"} <= visible_labels
        assert "H3" not in visible_labels
        assert not window.view.crystal_cell_actor.GetVisibility()
        assert len(window.view._crystal_legend_labels) >= 2
        roundtrip("contacts", transparent=True)

        select_site("O2")
        window.generate_crystal_figure_neighborhood(4.0)
        wait_for_generation()
        presentation = window.view.crystal_figure_presentation
        assert set(presentation.styles.values()) == {"Line", "Ellipsoid"}
        assert not window.view.crystal_cell_actor.GetVisibility()
        roundtrip("neighborhood", transparent=False)

        window.open_paths([str(layer)], asynchronous=False)
        select_site("O1")
        window.grow_crystal_figure_contacts(4.0, 1, {"hbond"})
        wait_for_generation()
        layer_molecule = window.view.molecule
        assert len(layer_molecule.atoms) == 15 and len(layer_molecule.bonds) == 10
        shifts = {tuple(row["cell_shift"]) for row in layer_molecule.metadata["crystal_instances"] if row["label"] == "O1"}
        assert shifts == {(0, 0, 0), (-1, 0, 0), (1, 0, 0), (0, -1, 0), (0, 1, 0)}
        assert {row["symmetry_code"] for row in window.view.crystal_figure_presentation.contacts if row["source"] == "cif_reported"} == {"1_655", "1_565"}
        window.view_crystal_along_axis("c")
        roundtrip("layer", transparent=True)
    finally:
        window.close()

    (tmp_path / "figures.json").write_text(json.dumps(signatures), encoding="utf-8")
    reopened = subprocess.run(
        [sys.executable, "-c", "import sys; from tests.gui_smoke.test_crystal_figure_workflow import "
         "_verify_reopened_figures; _verify_reopened_figures(sys.argv[1])", str(tmp_path)],
        cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=60,
    )
    assert reopened.returncode == 0, reopened.stdout + reopened.stderr
