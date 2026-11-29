from __future__ import annotations

from math import cos, pi, sin

import pytest
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from tests.qt_test_utils import make_qt_app


def _ring_cif(path, *, tilt=0.0):
    rows = []
    for ring, shift in enumerate(((0, 0, 0), (1, 0, 3.5))):
        for atom in range(6):
            y = 1.4 * sin(atom * pi / 3)
            angle = tilt if ring else 0.0
            point = (4 + shift[0] + 1.4 * cos(atom * pi / 3),
                     4 + shift[1] + y * cos(angle), 4 + shift[2] + y * sin(angle))
            rows.append(f"C{ring * 6 + atom + 1} C " + " ".join(f"{value / 12:.12f}" for value in point))
    path.write_text("""data_rings
_cell_length_a 12
_cell_length_b 12
_cell_length_c 12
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
""" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def _action(window, text):
    return next(action for action in window.findChildren(QtGui.QAction) if action.text() == text)


def _accept_modal():
    dialog = QtWidgets.QApplication.activeModalWidget()
    buttons = dialog.findChild(QtWidgets.QDialogButtonBox)
    QtTest.QTest.mouseClick(buttons.button(QtWidgets.QDialogButtonBox.Ok), QtCore.Qt.LeftButton)


def test_geometry_menu_selection_annotations_undo_and_scene_roundtrip(tmp_path):
    app = make_qt_app(require_vtk=True)
    from molecule_editor.gui.main_window import MainWindow

    window = MainWindow()
    restored = MainWindow()
    try:
        window.resize(1250, 900)
        window.open_paths([str(_ring_cif(tmp_path / "rings.cif"))], asynchronous=False)
        window.show()
        if app.platformName() == "windows":
            assert QtTest.QTest.qWaitForWindowExposed(window)
        _action(window, "論文用分子図").trigger()
        molecule = window.view.molecule
        original = [atom.pos() for atom in molecule.atoms]

        QtCore.QTimer.singleShot(0, _accept_modal)
        _action(window, "結合グラフから環を選択...").trigger()
        assert len(window.view.selected_atoms) == 6
        _action(window, "選択原子の最小二乗面").trigger()
        state = molecule.metadata["crystal_figure_state"]
        [first] = state["geometry_annotations"]
        assert first["groups"][0]["selection_source"] == "bond_graph_5_6_cycle_and_planarity"
        assert first["values"]["rms_deviation"] == pytest.approx(0, abs=1e-10)

        def select_second_ring():
            dialog = app.activeModalWidget()
            combo = dialog.findChild(QtWidgets.QComboBox)
            combo.setFocus()
            QtTest.QTest.keyClick(combo, QtCore.Qt.Key_End)
            _accept_modal()

        QtCore.QTimer.singleShot(0, select_second_ring)
        _action(window, "結合グラフから環を選択...").trigger()
        _action(window, "選択原子の最小二乗面").trigger()
        QtCore.QTimer.singleShot(0, _accept_modal)
        _action(window, "2平面を比較...").trigger()
        annotations = molecule.metadata["crystal_figure_state"]["geometry_annotations"]
        assert len(annotations) == 3
        comparison = annotations[-1]
        assert comparison["values"]["parallel_spacing"] == pytest.approx(3.5)
        assert comparison["values"]["in_plane_slip"] == pytest.approx(1)
        assert comparison["values"]["plane_angle"] == pytest.approx(0)
        assert len(window.view._crystal_measurement_labels) == 3
        assert len(window.view._crystal_legend_labels) == 3

        QtCore.QTimer.singleShot(0, _accept_modal)
        _action(window, "投影twistを測定...").trigger()
        assert molecule.metadata["crystal_figure_state"]["geometry_annotations"][-1]["values"]["projected_twist"] == pytest.approx(0)
        window.undo_action.trigger()
        assert len(molecule.metadata["crystal_figure_state"]["geometry_annotations"]) == 3

        scene = window.save_crystal_scene_to_path(tmp_path / "geometry")
        restored.open_paths([str(scene)], asynchronous=False)
        app.processEvents()
        assert restored.view.molecule.metadata["crystal_figure_state"]["geometry_annotations"] == molecule.metadata["crystal_figure_state"]["geometry_annotations"]
        assert [atom.pos() for atom in molecule.atoms] == original
        if app.platformName() == "windows":
            from molecule_editor.crystal.publication_export import CrystalFigureExportSettings

            window.view.renderer.GetActiveCamera().Azimuth(35)
            window.view.renderer.GetActiveCamera().Elevation(20)
            window.view.renderer.ResetCameraClippingRange()
            target = tmp_path / "geometry.png"
            window.export_publication_crystal_figure_to_path(target, CrystalFigureExportSettings(width_mm=140, height_mm=100, dpi=300, view_axis=None))
            image = QtGui.QImage(str(target))
            assert not image.isNull() and image.width() == 1654
            assert image.pixelColor(0, 0).alpha() == 0
            white = QtGui.QImage(image.size(), QtGui.QImage.Format_RGB32)
            white.fill(QtGui.QColor("white"))
            painter = QtGui.QPainter(white)
            painter.drawImage(0, 0, image)
            painter.end()
            assert white.save(str(tmp_path / "geometry-white.png"))
    finally:
        restored.close()
        window.close()


def test_candidate_dialog_changes_pi_criteria_and_undo_restores_candidates(tmp_path):
    app = make_qt_app(require_vtk=True)
    from molecule_editor.gui.main_window import MainWindow

    window = MainWindow()
    try:
        window.open_paths([str(_ring_cif(tmp_path / "contacts.cif"))], asynchronous=False)
        state = window._crystal_figure_state()
        state.update(contact_types=["pi_pi"], hydrogen_mode="all")
        window._commit_crystal_figure_state(state, "π candidates")
        assert len(window.view.crystal_figure_presentation.contacts) == 1

        def tighten_threshold():
            dialog = app.activeModalWidget()
            spin = dialog.findChild(QtWidgets.QDoubleSpinBox, "crystal_candidate_max_slip")
            spin.setFocus()
            spin.selectAll()
            QtTest.QTest.keyClicks(spin, "0.50")
            _accept_modal()

        QtCore.QTimer.singleShot(0, tighten_threshold)
        _action(window, "π・ハロゲン接触の候補条件...").trigger()
        molecule = window.view.molecule
        assert molecule.metadata["crystal_figure_state"]["contact_criteria"]["pi_pi"]["max_slip"] == .5
        assert len(window.view.crystal_figure_presentation.contacts) == 0
        window.undo_action.trigger()
        [candidate] = window.view.crystal_figure_presentation.contacts
        assert candidate["criteria"]["max_slip"] == 2.2
        assert candidate["source"] == "geometry_candidate"
    finally:
        window.close()


def test_tilted_ring_comparison_exports_angle_slip_and_generated_caption(tmp_path):
    from dataclasses import replace

    from molecule_editor.gui.main_window import MainWindow

    app = make_qt_app(require_vtk=True)
    if app.platformName() != "windows":
        pytest.skip("Requires native Windows VTK rendering")
    window = MainWindow()
    try:
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        window.open_paths([str(_ring_cif(tmp_path / "tilted.cif", tilt=pi / 6))], asynchronous=False)
        window.apply_crystal_figure_preset("molecule")
        for indices in (list(range(6)), list(range(6, 12))):
            window.view._set_selected_atoms(indices)
            _action(window, "選択原子の最小二乗面").trigger()
        QtCore.QTimer.singleShot(0, _accept_modal)
        _action(window, "2平面を比較...").trigger()
        row = window.view.molecule.metadata["crystal_figure_state"]["geometry_annotations"][-1]
        assert row["values"]["plane_angle"] == pytest.approx(30, abs=1e-8)
        assert row["values"]["in_plane_slip"] == pytest.approx(1, abs=1e-8)

        dialog = window.show_crystal_comparison()
        assert QtTest.QTest.qWaitForWindowExposed(dialog)
        for title, axis in (("法線方向から", "c"), ("配列を横から", "b")):
            window.view_crystal_along_axis(axis)
            dialog.add_current()
            dialog._captions[-1].setText(title)
        dialog._export = replace(dialog._export, width_mm=170, height_mm=102, dpi=160)
        dialog.scale.setValue(0.15)
        dialog.common.setChecked(True)
        app.processEvents()
        image = dialog.export_png(tmp_path / "semiconductor-comparison.png")
        caption = image.with_suffix(".txt").read_text(encoding="utf-8")
        assert "θ 30.00°" in caption and "slip 1.000 Å" in caption
        assert "0.15 Å/mm" in caption and "法線方向から" in caption and "配列を横から" in caption
        assert not QtGui.QImage(str(image)).isNull()
        dialog.close()
    finally:
        window.close()
