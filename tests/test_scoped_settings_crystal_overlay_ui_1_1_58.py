from __future__ import annotations

import numpy as np
import pytest
from PySide6 import QtWidgets

from tests.qt_test_utils import make_qt_app

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule
from molecule_editor.settings import DisplayGeometryCacheKey, SettingScope, StructureSettingsProfile


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _identity() -> SymmetryOperation:
    return SymmetryOperation(0, np.eye(3), np.zeros(3), "x,y,z")


def _inversion() -> SymmetryOperation:
    return SymmetryOperation(1, -np.eye(3), np.zeros(3), "-x,-y,-z")


def _crystal_molecule():
    crystal = CrystalStructure(
        name="overlay-scoped-crystal",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("O1", "O", np.asarray([0.10, 0.20, 0.30], dtype=float))],
        symmetry_ops=[_identity(), _inversion()],
    )
    return build_display_molecule(crystal, "asymmetric")


def _overlay_box(win, name: str):  # noqa: ANN001
    found = win.tool_area_widget.findChild(QtWidgets.QCheckBox, name)
    assert found is not None, name
    return found


def test_crystal_overlay_tool_section_edits_runtime_when_override_is_off(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        override = _overlay_box(win, "crystal_overlay_scope_override_box")
        hbond = _overlay_box(win, "crystal_overlay_hbond_visible_box")
        assert not override.isChecked()

        hbond.setChecked(True)

        assert win.runtime_settings.get("crystal_overlay.hbond_visible") is True
        assert "structure_settings" not in mol.metadata or "crystal_overlay.hbond_visible" not in mol.metadata["structure_settings"]
        assert win.view.crystal_hbond_visible is True
    finally:
        win.close()


def test_crystal_overlay_tool_section_edits_structure_when_override_is_on(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        win.runtime_settings.set("crystal_overlay.hbond_visible", False, win.settings_registry)
        override = _overlay_box(win, "crystal_overlay_scope_override_box")
        hbond = _overlay_box(win, "crystal_overlay_hbond_visible_box")

        override.setChecked(True)
        hbond.setChecked(True)

        profile = StructureSettingsProfile(mol, win.settings_registry)
        assert profile.get_section_scope("crystal_overlay") is SettingScope.STRUCTURE
        assert mol.metadata["structure_settings"]["crystal_overlay.hbond_visible"] is True
        assert win.runtime_settings.get("crystal_overlay.hbond_visible") is False
        assert win.view.crystal_hbond_visible is True
    finally:
        win.close()


def test_menu_runtime_change_does_not_override_structure_crystal_overlay(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        win.settings_writer.enable_structure_override_from_runtime(mol, "crystal_overlay", preserve_existing=False)
        win.settings_writer.write("crystal_overlay.hbond_visible", True, target="structure", molecule=mol)
        win._apply_crystal_overlay_settings_for_molecule(mol)
        assert win.view.crystal_hbond_visible is True

        win._set_crystal_interaction_layer("hbond", False)

        assert win.runtime_settings.get("crystal_overlay.hbond_visible") is False
        assert mol.metadata["structure_settings"]["crystal_overlay.hbond_visible"] is True
        assert win.view.crystal_hbond_visible is True
    finally:
        win.close()


def test_crystal_overlay_flags_do_not_change_display_geometry_cache_key() -> None:
    mol = _crystal_molecule()
    crystal_values = {
        "crystal.display_mode": "asymmetric",
        "crystal.packing_range": None,
        "crystal.raw_asu_symmetry_expansion": False,
        "crystal.molecule_preserving_packing": True,
        "crystal.major_occupancy_only": False,
        "crystal.min_occupancy_filter": None,
    }
    before = DisplayGeometryCacheKey.from_crystal_settings(mol, crystal_values)
    after_values = dict(crystal_values)
    after_values.update(
        {
            "crystal_overlay.cell_visible": False,
            "crystal_overlay.hbond_visible": True,
            "crystal_overlay.ellipsoid_visible": True,
            "crystal_overlay.void_visible": True,
        }
    )
    after = DisplayGeometryCacheKey.from_crystal_settings(mol, after_values)

    assert before == after


def test_crystal_overlay_missing_analysis_uses_status_not_modal(qt_app, monkeypatch) -> None:
    from molecule_editor.gui.main_window import MainWindow

    def fail_modal(*_args, **_kwargs):  # noqa: ANN001
        raise AssertionError("modal QMessageBox should not be used for overlay settings")

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", fail_modal)
    monkeypatch.setattr(QtWidgets.QMessageBox, "critical", fail_modal)
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", fail_modal)

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)

        win._set_crystal_overlay_runtime_setting("crystal_overlay.highlight_contact_visible", True)

        assert win.runtime_settings.get("crystal_overlay.highlight_contact_visible") is True
        assert win.view.crystal_highlight_contact_visible is False
    finally:
        win.close()
