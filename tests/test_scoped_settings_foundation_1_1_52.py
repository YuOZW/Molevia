from __future__ import annotations

from molecule_editor.config.app_settings import AppSettings
from molecule_editor.core.models import Molecule
from molecule_editor.settings import (
    DEFAULT_SETTINGS_REGISTRY,
    GlobalRuntimeSettings,
    PersistentSettingsProfile,
    SettingsResolver,
    SettingsWriteTarget,
    SettingsWriter,
    SettingScope,
    StructureSettingsProfile,
    invalidation_categories_for_settings,
)
from molecule_editor.settings.cache_keys import DisplayGeometryCacheKey
from molecule_editor.settings.migration import migrate_legacy_structure_settings


def _molecule(**metadata) -> Molecule:
    return Molecule("mol", "", [], metadata=dict(metadata))


def test_registry_contains_initial_visual_crystal_and_camera_sections() -> None:
    registry = DEFAULT_SETTINGS_REGISTRY

    assert registry.section("visual").label == "表示設定"
    assert "visual.color_mode" in registry.keys_for_section("visual")
    assert "crystal.display_mode" in registry.keys_for_section("crystal")
    assert "camera.projection_mode" in registry.keys_for_section("camera")
    assert registry.get("visual.color_mode").invalidates == frozenset({"material"})


def test_runtime_settings_initialize_from_app_settings() -> None:
    settings = AppSettings(default_color_mode="Monochrome", default_style_mode="Plastic", crystal_default_packing_mode="asu_symmetry")
    runtime = GlobalRuntimeSettings.from_app_settings(settings)

    assert runtime.get("visual.color_mode") == "Monochrome"
    assert runtime.get("visual.style_mode") == "Plastic"
    assert runtime.get("crystal.display_mode") == "asu_symmetry"


def test_persistent_profile_reads_and_writes_existing_app_settings_fields() -> None:
    settings = AppSettings(default_color_mode="Default")
    profile = PersistentSettingsProfile(settings)

    assert profile.get("visual.color_mode") == "Default"
    profile.set("visual.color_mode", "Monochrome")
    assert settings.default_color_mode == "Monochrome"


def test_resolver_uses_runtime_scope_by_default() -> None:
    settings = AppSettings(default_color_mode="Default")
    runtime = GlobalRuntimeSettings.from_app_settings(settings)
    runtime.set("visual.color_mode", "Monochrome")
    resolver = SettingsResolver(settings, runtime)
    mol = _molecule()

    assert resolver.section_scope(mol, "visual") is SettingScope.RUNTIME
    assert resolver.resolve("visual.color_mode", mol) == "Monochrome"


def test_resolver_uses_structure_scope_and_falls_back_to_runtime() -> None:
    settings = AppSettings(default_color_mode="Default", default_style_mode="Default")
    runtime = GlobalRuntimeSettings.from_app_settings(settings)
    runtime.set("visual.color_mode", "Monochrome")
    runtime.set("visual.style_mode", "Plastic")
    mol = _molecule()
    profile = StructureSettingsProfile(mol)
    profile.set_section_scope("visual", SettingScope.STRUCTURE)
    profile.set("visual.color_mode", "Default")
    resolver = SettingsResolver(settings, runtime)

    assert resolver.resolve("visual.color_mode", mol) == "Default"
    assert resolver.resolve("visual.style_mode", mol) == "Plastic"


def test_writer_targets_runtime_and_structure_and_marks_dirty() -> None:
    settings = AppSettings(default_color_mode="Default")
    runtime = GlobalRuntimeSettings.from_app_settings(settings)
    writer = SettingsWriter(settings, runtime)
    mol = _molecule()

    writer.write("visual.color_mode", "Monochrome", target=SettingsWriteTarget.RUNTIME)
    assert runtime.get("visual.color_mode") == "Monochrome"
    assert "structure_settings" not in mol.metadata

    writer.write("visual.color_mode", "Default", target=SettingsWriteTarget.STRUCTURE, molecule=mol)
    assert mol.metadata["settings_scope"]["visual"] == "structure"
    assert mol.metadata["structure_settings"]["visual.color_mode"] == "Default"
    assert "material" in mol.metadata["settings_dirty_categories"]


def test_enable_and_disable_structure_override_preserves_values() -> None:
    settings = AppSettings(default_color_mode="Default", default_style_mode="Flat")
    runtime = GlobalRuntimeSettings.from_app_settings(settings)
    runtime.set("visual.color_mode", "Monochrome")
    runtime.set("visual.style_mode", "Plastic")
    writer = SettingsWriter(settings, runtime)
    mol = _molecule()

    copied = writer.enable_structure_override_from_runtime(mol, "visual")
    assert copied["visual.color_mode"] == "Monochrome"
    assert copied["visual.style_mode"] == "Plastic"
    assert mol.metadata["settings_scope"]["visual"] == "structure"

    writer.disable_structure_override(mol, "visual")
    assert mol.metadata["settings_scope"]["visual"] == "runtime"
    assert mol.metadata["structure_settings"]["visual.color_mode"] == "Monochrome"


def test_reset_section_to_persistent_targets_runtime_or_structure() -> None:
    settings = AppSettings(default_color_mode="Default", default_style_mode="Flat")
    runtime = GlobalRuntimeSettings.from_app_settings(settings)
    runtime.set("visual.color_mode", "Monochrome")
    runtime.set("visual.style_mode", "Plastic")
    writer = SettingsWriter(settings, runtime)
    mol = _molecule()

    writer.reset_section_to_persistent("visual", target=SettingsWriteTarget.RUNTIME)
    assert runtime.get("visual.color_mode") == "Default"
    assert runtime.get("visual.style_mode") == "Flat"

    writer.write("visual.color_mode", "Monochrome", target=SettingsWriteTarget.STRUCTURE, molecule=mol)
    writer.reset_section_to_persistent("visual", target=SettingsWriteTarget.STRUCTURE, molecule=mol)
    assert mol.metadata["structure_settings"]["visual.color_mode"] == "Default"
    assert mol.metadata["structure_settings"]["visual.style_mode"] == "Flat"


def test_legacy_crystal_metadata_lazy_migration() -> None:
    mol = _molecule(
        crystal_display_mode="asu_symmetry_packing_2x2x2",
        crystal_cell_ranges=((0, 2), (0, 2), (0, 2)),
        crystal_raw_symmetry_expansion=True,
    )

    assert migrate_legacy_structure_settings(mol) is True
    assert mol.metadata.get("settings_scope", {}).get("crystal") is None
    assert mol.metadata["structure_settings"]["crystal.display_mode"] == "asu_symmetry_packing_2x2x2"
    assert mol.metadata["structure_settings"]["crystal.packing_range"] == ((0, 2), (0, 2), (0, 2))
    assert mol.metadata["structure_settings"]["crystal.raw_asu_symmetry_expansion"] is True


def test_dirty_categories_and_display_geometry_cache_key_exclude_material_settings() -> None:
    assert invalidation_categories_for_settings(["visual.color_mode"]) == {"material"}
    assert "crystal_geometry" in invalidation_categories_for_settings(["crystal.display_mode"])

    key_a = DisplayGeometryCacheKey(
        source_structure_id="cif-a",
        structure_revision=1,
        crystal_display_mode="packing_2x2x2",
        packing_range=((0, 2), (0, 2), (0, 2)),
        raw_asu_symmetry=False,
    )
    key_b = DisplayGeometryCacheKey(
        source_structure_id="cif-a",
        structure_revision=1,
        crystal_display_mode="packing_2x2x2",
        packing_range=((0, 2), (0, 2), (0, 2)),
        raw_asu_symmetry=False,
    )
    assert key_a == key_b
