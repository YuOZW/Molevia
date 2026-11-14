from __future__ import annotations

import numpy as np
import pytest

from tests.qt_test_utils import make_qt_app

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule
from molecule_editor.settings import SettingScope, StructureSettingsProfile


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _identity() -> SymmetryOperation:
    return SymmetryOperation(0, np.eye(3), np.zeros(3), "x,y,z")


def _inversion() -> SymmetryOperation:
    return SymmetryOperation(1, -np.eye(3), np.zeros(3), "-x,-y,-z")


def _crystal_molecule():
    crystal = CrystalStructure(
        name="scoped-crystal",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.10, 0.20, 0.30], dtype=float))],
        symmetry_ops=[_identity(), _inversion()],
    )
    return build_display_molecule(crystal, "asymmetric")


def _set_combo_data(combo, value: str) -> None:  # noqa: ANN001
    idx = combo.findData(value)
    assert idx >= 0
    combo.setCurrentIndex(idx)


def test_crystal_tool_section_edits_runtime_when_override_is_off(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        box = win.tool_area_widget.findChild(type(win._tool_crystal_override_box), "crystal_scope_override_box")
        combo = win.tool_area_widget.findChild(type(win._tool_crystal_display_combo), "crystal_display_mode_combo")
        assert box is not None
        assert combo is not None
        assert not box.isChecked()

        _set_combo_data(combo, "asu_symmetry_packing_2x2x2")

        assert win.runtime_settings.get("crystal.display_mode") == "asu_symmetry_packing_2x2x2"
        assert win.runtime_settings.get("crystal.raw_asu_symmetry_expansion") is True
        assert "structure_settings" not in mol.metadata or "crystal.display_mode" not in mol.metadata["structure_settings"]
        assert mol.metadata["crystal_display_mode"] == "asu_symmetry_packing_2x2x2"
        assert mol.metadata["crystal_raw_symmetry_expansion"] is True
    finally:
        win.close()


def test_crystal_tool_section_edits_structure_when_override_is_on(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        win.runtime_settings.set("crystal.display_mode", "asymmetric", win.settings_registry)
        box = win.tool_area_widget.findChild(type(win._tool_crystal_override_box), "crystal_scope_override_box")
        combo = win.tool_area_widget.findChild(type(win._tool_crystal_display_combo), "crystal_display_mode_combo")
        assert box is not None
        assert combo is not None

        box.setChecked(True)
        _set_combo_data(combo, "asu_symmetry_packing_2x2x2")

        profile = StructureSettingsProfile(mol, win.settings_registry)
        assert profile.get_section_scope("crystal") is SettingScope.STRUCTURE
        assert mol.metadata["structure_settings"]["crystal.display_mode"] == "asu_symmetry_packing_2x2x2"
        assert win.runtime_settings.get("crystal.display_mode") == "asymmetric"
        assert mol.metadata["crystal_display_mode"] == "asu_symmetry_packing_2x2x2"
    finally:
        win.close()


def test_menu_runtime_change_does_not_override_structure_crystal_settings(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        win.settings_writer.enable_structure_override_from_runtime(mol, "crystal", preserve_existing=False)
        win.settings_writer.write("crystal.display_mode", "asu_symmetry_packing_2x2x2", target="structure", molecule=mol)
        win.settings_writer.write("crystal.raw_asu_symmetry_expansion", True, target="structure", molecule=mol)
        win._apply_crystal_settings_for_molecule(mol, refresh_view=True)
        assert mol.metadata["crystal_display_mode"] == "asu_symmetry_packing_2x2x2"

        win._set_crystal_display_mode("packing_3x3x3")

        assert win.runtime_settings.get("crystal.display_mode") == "packing_3x3x3"
        assert mol.metadata["structure_settings"]["crystal.display_mode"] == "asu_symmetry_packing_2x2x2"
        assert mol.metadata["crystal_display_mode"] == "asu_symmetry_packing_2x2x2"
    finally:
        win.close()
