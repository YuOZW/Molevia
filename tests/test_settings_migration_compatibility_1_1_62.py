from __future__ import annotations

import pytest

from molecule_editor.config.app_settings import AppSettings
from molecule_editor.core.models import Molecule
from molecule_editor.settings import GlobalRuntimeSettings, SettingScope, SettingsResolver, SettingsWriter, StructureSettingsProfile
from molecule_editor.settings.migration import migrate_legacy_structure_settings
from molecule_editor.settings.structure_profile import (
    SETTINGS_MIGRATION_METADATA_KEY,
    SETTINGS_SCHEMA_VERSION,
    SETTINGS_SCOPE_SCHEMA_VERSION_METADATA_KEY,
    STRUCTURE_SETTINGS_SCHEMA_VERSION_METADATA_KEY,
)


def _molecule(**metadata) -> Molecule:
    return Molecule("legacy", "", [], metadata=dict(metadata))


def _resolver(runtime_updates: dict[str, object] | None = None) -> SettingsResolver:
    settings = AppSettings()
    runtime = GlobalRuntimeSettings.from_app_settings(settings)
    for key, value in (runtime_updates or {}).items():
        runtime.set(key, value)
    return SettingsResolver(settings, runtime)


def test_legacy_crystal_display_metadata_resolves_without_creating_structure_settings() -> None:
    mol = _molecule(
        crystal_display_mode="packing_2x2x2",
        crystal_cell_ranges=((0, 2), (0, 2), (0, 2)),
        crystal_raw_symmetry_expansion=True,
    )
    resolver = _resolver({"crystal.display_mode": "asymmetric"})

    assert resolver.section_scope(mol, "crystal") is SettingScope.RUNTIME
    assert resolver.resolve("crystal.display_mode", mol) == "packing_2x2x2"
    assert resolver.resolve("crystal.packing_range", mol) == ((0, 2), (0, 2), (0, 2))
    assert resolver.resolve("crystal.raw_asu_symmetry_expansion", mol) is True
    assert "structure_settings" not in mol.metadata
    assert STRUCTURE_SETTINGS_SCHEMA_VERSION_METADATA_KEY not in mol.metadata


def test_legacy_camera_projection_metadata_resolves_as_effective_setting() -> None:
    mol = _molecule(camera_projection_mode="Orthographic")
    resolver = _resolver({"camera.projection_mode": "Perspective"})

    assert resolver.section_scope(mol, "camera") is SettingScope.RUNTIME
    assert resolver.resolve("camera.projection_mode", mol) == "Orthographic"
    assert "structure_settings" not in mol.metadata


def test_legacy_crystal_overlay_metadata_resolves_without_eager_migration() -> None:
    mol = _molecule(
        crystal_cell_visible=False,
        crystal_hbond_visible=True,
        crystal_short_contact_visible=True,
        crystal_ellipsoid_probability=95,
        crystal_polyhedra_enabled=True,
    )
    resolver = _resolver(
        {
            "crystal_overlay.cell_visible": True,
            "crystal_overlay.hbond_visible": False,
            "crystal_overlay.short_contact_visible": False,
            "crystal_overlay.ellipsoid_probability": 50,
            "crystal_overlay.polyhedra_enabled": False,
        }
    )

    assert resolver.section_scope(mol, "crystal_overlay") is SettingScope.RUNTIME
    assert resolver.resolve("crystal_overlay.cell_visible", mol) is False
    assert resolver.resolve("crystal_overlay.hbond_visible", mol) is True
    assert resolver.resolve("crystal_overlay.short_contact_visible", mol) is True
    assert resolver.resolve("crystal_overlay.ellipsoid_probability", mol) == 95
    assert resolver.resolve("crystal_overlay.polyhedra_enabled", mol) is True
    assert "structure_settings" not in mol.metadata


def test_force_migration_copies_legacy_values_and_marks_schema_versions() -> None:
    mol = _molecule(
        crystal_display_mode="packing_3x3x3",
        camera_projection_mode="Orthographic",
        crystal_hbond_visible=True,
        crystal_ellipsoid_probability=70,
    )

    assert migrate_legacy_structure_settings(mol) is True

    values = mol.metadata["structure_settings"]
    assert values["crystal.display_mode"] == "packing_3x3x3"
    assert values["camera.projection_mode"] == "Orthographic"
    assert values["crystal_overlay.hbond_visible"] is True
    assert values["crystal_overlay.ellipsoid_probability"] == 70
    assert mol.metadata[STRUCTURE_SETTINGS_SCHEMA_VERSION_METADATA_KEY] == SETTINGS_SCHEMA_VERSION
    assert SETTINGS_MIGRATION_METADATA_KEY in mol.metadata
    assert mol.metadata[SETTINGS_MIGRATION_METADATA_KEY]["legacy_metadata"] is True


def test_scope_schema_version_is_written_when_section_scope_changes() -> None:
    settings = AppSettings()
    runtime = GlobalRuntimeSettings.from_app_settings(settings)
    mol = _molecule(crystal_display_mode="packing_2x2x2")
    writer = SettingsWriter(settings, runtime)

    writer.enable_structure_override_from_runtime(mol, "crystal", preserve_existing=True)
    profile = StructureSettingsProfile(mol)

    assert profile.get_section_scope("crystal") is SettingScope.STRUCTURE
    assert mol.metadata[SETTINGS_SCOPE_SCHEMA_VERSION_METADATA_KEY] == SETTINGS_SCHEMA_VERSION
    assert mol.metadata[STRUCTURE_SETTINGS_SCHEMA_VERSION_METADATA_KEY] == SETTINGS_SCHEMA_VERSION
    assert mol.metadata["structure_settings"]["crystal.display_mode"] == "packing_2x2x2"


def test_nonforced_migration_keeps_runtime_scope_read_only() -> None:
    mol = _molecule(
        crystal_display_mode="packing_2x2x2",
        camera_projection_mode="Orthographic",
        crystal_hbond_visible=True,
    )

    assert migrate_legacy_structure_settings(mol, force=False) is False
    resolver = _resolver()
    assert resolver.resolve("crystal.display_mode", mol) == "packing_2x2x2"
    assert resolver.resolve("camera.projection_mode", mol) == "Orthographic"
    assert resolver.resolve("crystal_overlay.hbond_visible", mol) is True
    assert "structure_settings" not in mol.metadata
    assert STRUCTURE_SETTINGS_SCHEMA_VERSION_METADATA_KEY not in mol.metadata
