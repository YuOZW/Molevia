from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtTest, QtWidgets

from tests.qt_test_utils import make_qt_app

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT_DIR = ROOT / "test_calculation_logs/gui_debug/beta_runs/20261115_crystal_display_settings_dedup_01"


def test_crystal_settings_have_one_control_per_setting_and_rename_button() -> None:
    make_qt_app(require_vtk=True)
    from molecule_editor.core.molecule_io import read_cif
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        win.resize(1420, 920)
        win._add_molecule(read_cif(str(ROOT / "tests/fixtures/crystal/minimal.cif")), activate=True)
        win.show()
        QtTest.QTest.qWait(300)
        overlay = win.tool_area_widget.findChild(QtWidgets.QWidget, "toolSection_crystal.overlay.settings")
        analysis = win.tool_area_widget.findChild(QtWidgets.QWidget, "toolSection_crystal.analysis")
        assert overlay is not None and analysis is not None
        for section_name in ("toolSection_crystal.overlay.settings", "toolSection_crystal.analysis"):
            section_widget = win.tool_area_widget.findChild(QtWidgets.QWidget, section_name)
            assert section_widget is not None
            section_widget.header_button.setChecked(True)
        for section_name in ("toolSection_crystal.common", "toolSection_crystal.interactions"):
            section_widget = win.tool_area_widget.findChild(QtWidgets.QWidget, section_name)
            if section_widget is not None:
                section_widget.header_button.setChecked(False)
        analysis.setMinimumHeight(300)
        overlay.setMinimumHeight(130)
        checkbox_keys = [
            "crystal_overlay.cell_visible", "crystal_overlay.hbond_visible",
            "crystal_overlay.short_contact_visible", "crystal_overlay.halogen_visible",
            "crystal_overlay.pi_visible", "crystal_overlay.ch_pi_visible",
            "crystal_overlay.ellipsoid_visible",
        ]
        for key in checkbox_keys:
            boxes = [box for box in win.tool_area_widget.findChildren(QtWidgets.QCheckBox)
                     if box.property("molevia_setting_key") == key]
            assert len(boxes) == 1, (key, len(boxes))
        overlay_boxes = overlay.findChildren(QtWidgets.QCheckBox)
        assert {box.property("molevia_setting_key") for box in overlay_boxes if box.property("molevia_setting_key")} == {
            "crystal_overlay.custom_contact_visible", "crystal_overlay.highlight_contact_visible"
        }
        for key in (
            "crystal_overlay.miller_plane_visible", "crystal_overlay.void_visible",
            "crystal_overlay.polyhedra_enabled", "crystal_overlay.morphology_visible",
        ):
            assert not any(box.property("molevia_setting_key") == key for box in overlay_boxes)
        ellipsoid_box = analysis.findChild(QtWidgets.QCheckBox, "crystal_overlay_ellipsoid_visible_box")
        assert ellipsoid_box is not None
        assert ellipsoid_box.text() == "熱楕円体/ADP"
        buttons = [b for b in analysis.findChildren(QtWidgets.QPushButton) if b.text() == "熱楕円体の表示設定"]
        assert len(buttons) == 1
        ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        assert win.grab().save(str(ARTIFACT_DIR / "02_after_deduplication.png"))
        assert overlay.grab().save(str(ARTIFACT_DIR / "05_overlay_settings_after.png"))
        assert analysis.grab().save(str(ARTIFACT_DIR / "06_analysis_settings_after.png"))

        ellipsoid_box.setChecked(True)
        assert win.runtime_settings.get("crystal_overlay.ellipsoid_visible") is True
        assert win.view.crystal_ellipsoid_visible is True
        ellipsoid_box.setChecked(False)
        assert win.runtime_settings.get("crystal_overlay.ellipsoid_visible") is False
        assert win.view.crystal_ellipsoid_visible is False

        # Verify the canonical analysis checkbox still drives rendering and
        # structure-scoped override behavior without writing the global value.
        override = win.tool_area_widget.findChild(QtWidgets.QCheckBox, "crystal_overlay_scope_override_box")
        assert override is not None
        override.setChecked(True)
        ellipsoid_box.setChecked(True)
        mol = win.view.molecule
        assert mol.metadata["structure_settings"]["crystal_overlay.ellipsoid_visible"] is True
        assert win.view.crystal_ellipsoid_visible is True
        ellipsoid_box.setChecked(False)
        assert mol.metadata["structure_settings"]["crystal_overlay.ellipsoid_visible"] is False

        def close_dialog() -> None:
            dialog = QtWidgets.QApplication.activeModalWidget()
            assert dialog is not None
            assert dialog.windowTitle() == "原子変位楕円体の表示設定"
            dialog.accept()

        QtCore.QTimer.singleShot(100, close_dialog)
        buttons[0].click()
    finally:
        win.close()


def test_ortep_cross_lines_exclude_hydrogen_but_keep_heavy_atoms() -> None:
    make_qt_app(require_vtk=True)
    from molecule_editor.core.molecule_io import read_cif
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    view = VTKMoleculeView()
    try:
        view.resize(720, 560)
        view.show()
        QtTest.QTest.qWait(120)
        molecule = read_cif(str(ROOT / "tests/fixtures/crystal/minimal.cif"))
        for record in molecule.metadata["crystal_instances"]:
            record["uiso"] = 0.02
        view.set_molecule(molecule)
        view.set_crystal_ellipsoid_style("ortep")
        view.set_crystal_ellipsoid_visible(True)
        QtTest.QTest.qWait(250)
        assert {atom.symbol for atom in view.molecule.atoms} >= {"O", "H"}
        actor = view.crystal_ellipsoid_cross_lines_actor
        assert actor is not None and actor.GetVisibility()
        polydata = actor.GetMapper().GetInput()
        heavy_count = sum(atom.symbol.upper() not in {"H", "D", "T"} for atom in view.molecule.atoms)
        hydrogen_count = sum(atom.symbol.upper() in {"H", "D", "T"} for atom in view.molecule.atoms)
        assert hydrogen_count >= 1 and heavy_count >= 1
        assert polydata.GetNumberOfLines() == heavy_count * 3
        assert polydata.GetNumberOfPoints() == heavy_count * 3 * 65
        ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        assert view.capture_qimage(transparent=False, scale=1).save(
            str(ARTIFACT_DIR / "03_ortep_hydrogen_lines_suppressed.png")
        )
        camera = view.renderer.GetActiveCamera()
        camera.Azimuth(23)
        camera.Elevation(11)
        view._render()
        QtTest.QTest.qWait(100)
        assert view.crystal_ellipsoid_cross_lines_actor is actor
        assert polydata.GetNumberOfLines() == heavy_count * 3
        assert view.capture_qimage(transparent=False, scale=1).save(
            str(ARTIFACT_DIR / "04_ortep_after_camera_rotation.png")
        )
    finally:
        view.close()
