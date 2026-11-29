from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from tests.qt_test_utils import make_qt_app


def _fixture(path: Path, dy: float, *, hydrate: bool = False) -> Path:
    path.write_text(f"""data_compare
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_space_group_name_H-M_alt 'P 1'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
O1 O 0.30 {0.50 + dy} 0.5
O2 O 0.70 {0.50 + dy} 0.5
N1 N 0.45 {0.60 + dy} 0.5
C1 C 0.55 {0.68 + dy} 0.5
""" + ("Ow O 0.75 0.77 0.82\nHw1 H 0.84 0.77 0.82\nHw2 H 0.75 0.86 0.82\n" if hydrate else ""), encoding="utf-8")
    return path


def _red_marker_distance(image, left: int, right: int) -> float:
    from PySide6 import QtGui

    rgba = image.convertToFormat(QtGui.QImage.Format_RGBA8888)
    pixels = np.frombuffer(rgba.constBits(), dtype=np.uint8).reshape(rgba.height(), rgba.width(), 4)
    crop = pixels[:, left:right].astype(np.int16)
    mask = (crop[:, :, 0] > 85) & (crop[:, :, 0] > 2 * crop[:, :, 1]) & (crop[:, :, 0] > 2 * crop[:, :, 2])
    _, x = np.where(mask)
    assert len(x) > 50
    middle = (x.min() + x.max()) / 2
    return float(np.mean(x[x > middle]) - np.mean(x[x < middle]))


def _verify_comparison_restart(scene_path: str) -> None:
    from molecule_editor.crystal.comparison_figure import ComparisonPanel, read_crystal_comparison
    from molecule_editor.gui.main_window import MainWindow
    from PySide6 import QtGui, QtTest

    bank = Path(scene_path)
    app = make_qt_app(require_vtk=True)
    window = MainWindow()
    try:
        window.show()
        window.open_paths([str(bank)], asynchronous=False, source="startup")
        dialog = window._crystal_comparison_window
        assert QtTest.QTest.qWaitForWindowExposed(dialog)
        app.processEvents()
        snapshot = dialog.snapshot()
        assert snapshot.angstrom_per_mm == pytest.approx(0.14)
        assert snapshot.sync_cameras
        assert snapshot.caption_override == "Saved comparison caption."
        assert snapshot.fit["result"]["evaluation_rmsd"] < 1e-10
        assert len(snapshot.panels) == 2
        assert snapshot.panels[0].molecule(bank).metadata["crystal_figure_state"]["geometry_annotations"]
        assert snapshot.panels[0].molecule(bank).metadata["crystal_figure_state"]["component_roles"]
        target = dialog.export_png(bank.with_name("reopened.png"))
        assert QtGui.QImage(str(target)) == QtGui.QImage(str(bank.with_suffix(".png")))
        assert target.with_suffix(".txt").read_text(encoding="utf-8") == "Saved comparison caption."
        camera = dialog._views[0].renderer.GetActiveCamera()
        camera.Azimuth(18)
        app.processEvents()
        assert dialog._views[1].renderer.GetActiveCamera().GetDirectionOfProjection() == pytest.approx(camera.GetDirectionOfProjection())
        dialog._views[0].restore_camera_state(snapshot.panels[0].molecule(bank).metadata["crystal_scene_camera"])
        app.processEvents()
        dialog.common.setChecked(False)
        assert dialog.snapshot().angstrom_per_mm is None
        for panel, view in zip(snapshot.panels, dialog._views, strict=True):
            assert view.camera_state()["parallel_scale"] == pytest.approx(panel.independent_camera["parallel_scale"])
        dialog.add_panel(ComparisonPanel("水和物の水を強調", bank.with_name("water-visible.molevia-scene").read_bytes()))
        dialog.common.setChecked(True)
        dialog._export = replace(dialog._export, height_mm=120, transparent_background=True)
        app.processEvents()
        three = dialog.export_png(bank.with_name("hydrate-3-panels.png"))
        assert len(read_crystal_comparison(three.with_suffix(".molevia-comparison")).panels) == 3
        assert QtGui.QImage(str(three)).pixelColor(0, 0).alpha() == 0
        dialog.add_panel(replace(snapshot.panels[1], title="無水物"))
        dialog.selected.setCurrentIndex(3)
        dialog.move_selected_forward()
        app.processEvents()
        four = dialog.export_png(bank.with_name("hydrate-4-panels.png"))
        assert [item.title for item in read_crystal_comparison(four.with_suffix(".molevia-comparison")).panels][-2:] == ["無水物", "水和物の水を強調"]
        payload = json.loads(bank.read_bytes())
        payload["fit"]["result"]["fit_pairs"][0]["reference_id"] = "nonexistent"
        invalid = bank.with_name("unresolved.molevia-comparison")
        invalid.write_text(json.dumps(payload), encoding="utf-8")
        dialog.load(invalid)
        assert dialog.snapshot().fit is None and len(dialog._views) == 2
        assert dialog.status.text()
        payload["schema_version"] = 900
        invalid.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(ValueError, match="版"):
            read_crystal_comparison(invalid)
        dialog.close()
    finally:
        window.close()


def test_comparison_gui_fit_scale_and_restart(tmp_path):
    from molecule_editor.crystal.comparison_figure import comparison_caption
    from molecule_editor.crystal.component_roles import assign_component_role, component_role_rows
    from molecule_editor.gui.main_window import MainWindow
    from PySide6 import QtGui, QtTest

    app = make_qt_app(require_vtk=True)
    if app.platformName() != "windows":
        pytest.skip("Requires native Windows VTK rendering")
    window = MainWindow()
    try:
        window.show()
        assert QtTest.QTest.qWaitForWindowExposed(window)
        window.open_paths([str(_fixture(tmp_path / "reference.cif", 0, hydrate=True)), str(_fixture(tmp_path / "mobile.cif", 0.01))], asynchronous=False)
        docs = [item for item in window.molecules if window._is_crystal_molecule(item)]
        assert len(docs) == 2
        dialog = window.show_crystal_comparison()
        assert QtTest.QTest.qWaitForWindowExposed(dialog)
        for index, doc in enumerate(docs):
            window._display_molecule_from_tree(doc, reset_camera=True)
            window.apply_crystal_figure_preset("molecule")
            if index == 0:
                window.view._set_selected_atoms([0, 1, 2])
                window.add_crystal_geometry_annotation("plane")
                water_index = next(i for i, record in enumerate(doc.metadata["crystal_instances"]) if record["label"] == "Ow")
                water = next(row for row in component_role_rows(doc) if water_index in row.indices)
                state = assign_component_role(doc, window._crystal_figure_state(), water.component_id,
                                              role="water", label="結晶水", scope="displayed_molecule", visible=True, style="VDW")
                window._commit_crystal_figure_state(state, "Water")
                window.save_crystal_scene_to_path(tmp_path / "water-visible.molevia-scene")
                state = assign_component_role(doc, window._crystal_figure_state(), water.component_id,
                                              role="water", label="結晶水", scope="displayed_molecule", visible=False)
                window._commit_crystal_figure_state(state, "Water omitted")
            dialog.add_current()
        app.processEvents()
        fit = dialog.fit_panels(0, 1, [[0, 0], [1, 1], [2, 2]], evaluation_pairs=[[3, 3]])
        assert fit["evaluation_rmsd"] < 1e-10
        assert float(np.linalg.det(fit["rotation"])) == pytest.approx(1)
        assert dialog.stack.currentWidget() is dialog._overlay
        overlay_labels = {label.mapper.GetInput() for label, _ in dialog._overlay._crystal_measurement_labels}
        assert {"O1", "O2"} <= overlay_labels and "Ow" not in overlay_labels
        dialog.mode.setCurrentIndex(dialog.mode.findData("panels"))
        dialog.sync.setChecked(True)
        dialog.common.setChecked(True)
        dialog.scale.setValue(0.14)
        dialog._export = replace(dialog._export, width_mm=160, height_mm=80, dpi=160)
        app.processEvents()
        initial = dialog.snapshot()
        caption = comparison_caption(initial, tmp_path / "comparison.molevia-comparison")
        assert "0.14 Å/mm" in caption and "RMSD" in caption
        assert "結晶水（water）表示 0、一部表示 0、省略 1分子" in caption
        dialog._caption_override = "Saved comparison caption."
        image_path = dialog.export_png(tmp_path / "comparison.png")
        image = QtGui.QImage(str(image_path))
        assert not image.isNull()
        middle = image.width() // 2
        first = _red_marker_distance(image, 0, middle)
        second = _red_marker_distance(image, middle, image.width())
        assert first == pytest.approx(second, abs=1.5)
        assert first == pytest.approx(4 / 0.14 * 160 / 25.4, abs=2)
        path = image_path.with_suffix(".molevia-comparison")
        dialog.close()
        restarted = subprocess.run(
            [sys.executable, "-c", "import sys; from tests.gui_smoke.test_crystal_comparison_d3 import "
             "_verify_comparison_restart; _verify_comparison_restart(sys.argv[1])", str(path)],
            cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=60,
        )
        assert restarted.returncode == 0, restarted.stdout + restarted.stderr
    finally:
        window.close()
