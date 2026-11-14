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
        name="analysis-scoped-crystal",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.10, 0.20, 0.30], dtype=float))],
        symmetry_ops=[_identity(), _inversion()],
    )
    return build_display_molecule(crystal, "asymmetric")


def _child(win, cls, name: str):  # noqa: ANN001
    found = win.tool_area_widget.findChild(cls, name)
    assert found is not None, name
    return found


def test_analysis_registry_contains_parameter_section_without_results() -> None:
    from molecule_editor.settings import DEFAULT_SETTINGS_REGISTRY

    registry = DEFAULT_SETTINGS_REGISTRY
    keys = set(registry.keys_for_section("analysis"))

    assert {
        "analysis.xrd_wavelength",
        "analysis.xrd_two_theta_max",
        "analysis.xrd_fwhm",
        "analysis.void_probe_radius",
        "analysis.void_grid",
        "analysis.custom_contact_element1",
        "analysis.custom_contact_element2",
        "analysis.custom_contact_min",
        "analysis.custom_contact_max",
        "analysis.custom_contact_include_intra",
        "analysis.custom_contact_exclude_bonded",
        "analysis.interaction_grow_radius",
        "analysis.interaction_grow_generations",
    }.issubset(keys)
    assert not any("last_" in key or key.endswith("contacts") for key in keys)
    assert "analysis_xrd" in registry.get("analysis.xrd_wavelength").invalidates
    assert "crystal_geometry" not in registry.get("analysis.xrd_wavelength").invalidates


def test_analysis_tool_section_edits_runtime_when_override_is_off(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        override = _child(win, QtWidgets.QCheckBox, "analysis_scope_override_box")
        wavelength = _child(win, QtWidgets.QDoubleSpinBox, "analysis_xrd_wavelength_spin")
        probe = _child(win, QtWidgets.QDoubleSpinBox, "analysis_void_probe_radius_spin")
        element1 = _child(win, QtWidgets.QLineEdit, "analysis_custom_contact_element1_edit")
        grow_radius = _child(win, QtWidgets.QDoubleSpinBox, "analysis_interaction_grow_radius_spin")
        assert not override.isChecked()

        wavelength.setValue(1.23456)
        probe.setValue(1.7)
        element1.setText("Cl")
        element1.editingFinished.emit()
        grow_radius.setValue(12.5)

        assert win.runtime_settings.get("analysis.xrd_wavelength") == pytest.approx(1.23456)
        assert win.runtime_settings.get("analysis.void_probe_radius") == pytest.approx(1.7)
        assert win.runtime_settings.get("analysis.custom_contact_element1") == "Cl"
        assert win.runtime_settings.get("analysis.interaction_grow_radius") == pytest.approx(12.5)
        assert "structure_settings" not in mol.metadata or not any(key.startswith("analysis.") for key in mol.metadata["structure_settings"])
        assert {"analysis_xrd", "analysis_void", "analysis_custom_contact", "analysis_interaction_grow"}.issubset(set(mol.metadata.get("settings_dirty_categories", [])))
    finally:
        win.close()


def test_analysis_tool_section_edits_structure_when_override_is_on(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        win.runtime_settings.set("analysis.xrd_wavelength", 1.5406, win.settings_registry)
        override = _child(win, QtWidgets.QCheckBox, "analysis_scope_override_box")
        wavelength = _child(win, QtWidgets.QDoubleSpinBox, "analysis_xrd_wavelength_spin")
        max_dist = _child(win, QtWidgets.QDoubleSpinBox, "analysis_custom_contact_max_spin")
        generations = _child(win, QtWidgets.QSpinBox, "analysis_interaction_grow_generations_spin")

        override.setChecked(True)
        wavelength.setValue(0.71073)
        max_dist.setValue(3.21)
        generations.setValue(3)

        profile = StructureSettingsProfile(mol, win.settings_registry)
        assert profile.get_section_scope("analysis") is SettingScope.STRUCTURE
        assert mol.metadata["structure_settings"]["analysis.xrd_wavelength"] == pytest.approx(0.71073)
        assert mol.metadata["structure_settings"]["analysis.custom_contact_max"] == pytest.approx(3.21)
        assert mol.metadata["structure_settings"]["analysis.interaction_grow_generations"] == 3
        assert win.runtime_settings.get("analysis.xrd_wavelength") == pytest.approx(1.5406)
        assert {"analysis_xrd", "analysis_custom_contact", "analysis_interaction_grow"}.issubset(set(mol.metadata.get("settings_dirty_categories", [])))
    finally:
        win.close()


def test_analysis_runtime_change_does_not_override_structure_analysis(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        win.settings_writer.enable_structure_override_from_runtime(mol, "analysis", preserve_existing=False)
        win.settings_writer.write("analysis.void_grid", 32, target="structure", molecule=mol)

        win._set_analysis_runtime_setting("analysis.void_grid", 48)

        assert win.runtime_settings.get("analysis.void_grid") == 48
        assert mol.metadata["structure_settings"]["analysis.void_grid"] == 32
        assert win.settings_resolver.resolve("analysis.void_grid", mol) == 32
    finally:
        win.close()


def test_analysis_conditions_do_not_change_display_geometry_cache_key() -> None:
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
            "analysis.xrd_wavelength": 0.71073,
            "analysis.void_probe_radius": 1.8,
            "analysis.custom_contact_max": 3.2,
            "analysis.interaction_grow_radius": 12.0,
        }
    )
    after = DisplayGeometryCacheKey.from_crystal_settings(mol, after_values)

    assert before == after


def test_analysis_dialog_options_are_resolved_from_effective_settings(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        win.runtime_settings.set("analysis.xrd_wavelength", 0.71073, win.settings_registry)
        win.runtime_settings.set("analysis.void_probe_radius", 1.9, win.settings_registry)
        win.runtime_settings.set("analysis.custom_contact_element1", "N", win.settings_registry)
        win.runtime_settings.set("analysis.interaction_grow_generations", 4, win.settings_registry)

        xrd = win._xrd_options_from_analysis_settings(mol)
        void = win._void_options_from_analysis_settings(mol)
        custom = win._custom_contact_options_from_analysis_settings(mol)
        grow = win._interaction_grow_options_from_analysis_settings(mol)

        assert xrd.wavelength == pytest.approx(0.71073)
        assert void.probe_radius == pytest.approx(1.9)
        assert custom["element1"] == "N"
        assert grow["generations"] == 4
    finally:
        win.close()


def test_legacy_analysis_metadata_migrates_only_when_override_is_enabled() -> None:
    from molecule_editor.config.app_settings import AppSettings
    from molecule_editor.settings import GlobalRuntimeSettings, SettingsResolver, SettingsWriter

    mol = _crystal_molecule()
    mol.metadata.update(
        {
            "crystal_xrd_wavelength": 0.71073,
            "crystal_void_probe_radius": 1.8,
            "crystal_custom_contact_element1": "O",
            "crystal_interaction_grow_generations": 2,
            "crystal_last_xrd_pattern": {"x": [1.0]},
            "crystal_custom_contacts": [{"i": 0, "j": 1}],
        }
    )
    settings = AppSettings()
    runtime = GlobalRuntimeSettings.from_app_settings(settings)
    resolver = SettingsResolver(settings, runtime)

    assert resolver.resolve("analysis.xrd_wavelength", mol) == pytest.approx(1.5406)
    assert "structure_settings" not in mol.metadata

    writer = SettingsWriter(settings, runtime)
    writer.enable_structure_override_from_runtime(mol, "analysis", preserve_existing=True)

    assert mol.metadata["structure_settings"]["analysis.xrd_wavelength"] == pytest.approx(0.71073)
    assert mol.metadata["structure_settings"]["analysis.void_probe_radius"] == pytest.approx(1.8)
    assert mol.metadata["structure_settings"]["analysis.custom_contact_element1"] == "O"
    assert mol.metadata["structure_settings"]["analysis.interaction_grow_generations"] == 2
    assert "crystal_last_xrd_pattern" not in mol.metadata["structure_settings"]
    assert "crystal_custom_contacts" not in mol.metadata["structure_settings"]
