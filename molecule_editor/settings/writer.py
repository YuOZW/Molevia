from __future__ import annotations

from typing import Any

from molecule_editor.core.models import Molecule
from molecule_editor.settings.dirty import invalidation_categories_for_settings, mark_molecule_dirty
from molecule_editor.settings.migration import migrate_legacy_structure_settings
from molecule_editor.settings.persistent_profile import PersistentSettingsProfile
from molecule_editor.settings.registry import SettingsRegistry, DEFAULT_SETTINGS_REGISTRY
from molecule_editor.settings.runtime_profile import GlobalRuntimeSettings
from molecule_editor.settings.scopes import SettingScope, SettingsWriteTarget
from molecule_editor.settings.structure_profile import StructureSettingsProfile


class SettingsWriter:
    """Write settings to a selected scope without exposing storage details to UI."""

    def __init__(self, preferences, runtime_settings: GlobalRuntimeSettings, registry: SettingsRegistry | None = None, *, persistent_profile: PersistentSettingsProfile | None = None) -> None:
        self.runtime_settings = runtime_settings
        self.registry = registry or DEFAULT_SETTINGS_REGISTRY
        self.persistent = persistent_profile or PersistentSettingsProfile(preferences, self.registry)

    @property
    def preferences(self):  # noqa: ANN201
        return self.persistent.preferences

    def write(self, key: str, value: Any, *, target: SettingsWriteTarget | str, molecule: Molecule | None = None, save_persistent: bool = False) -> Any:
        target = SettingsWriteTarget.coerce(target)
        if target is SettingsWriteTarget.PERSISTENT:
            normalized = self.persistent.set(key, value, save=save_persistent)
        elif target is SettingsWriteTarget.RUNTIME:
            normalized = self.runtime_settings.set(key, value, self.registry)
        else:
            if molecule is None:
                raise ValueError("molecule is required for structure settings writes")
            profile = StructureSettingsProfile(molecule, self.registry)
            normalized = profile.set(key, value)
            profile.set_section_scope(self.registry.get(key).section, SettingScope.STRUCTURE)
            mark_molecule_dirty(molecule, self.registry.get(key).invalidates)
            return normalized
        return normalized

    def write_section(self, section_key: str, values: dict[str, Any], *, target: SettingsWriteTarget | str, molecule: Molecule | None = None, save_persistent: bool = False) -> dict[str, Any]:
        updated: dict[str, Any] = {}
        for key in self.registry.keys_for_section(section_key):
            if key in values:
                updated[key] = self.write(key, values[key], target=target, molecule=molecule, save_persistent=save_persistent)
        if molecule is not None:
            categories = invalidation_categories_for_settings(updated, self.registry)
            if categories:
                mark_molecule_dirty(molecule, categories)
        return updated

    def set_section_scope(self, molecule: Molecule, section_key: str, scope: SettingScope | str) -> SettingScope:
        profile = StructureSettingsProfile(molecule, self.registry)
        return profile.set_section_scope(section_key, scope)

    def enable_structure_override_from_runtime(self, molecule: Molecule, section_key: str, *, preserve_existing: bool = True) -> dict[str, Any]:
        if preserve_existing:
            migrate_legacy_structure_settings(molecule, self.registry, force=True)
        profile = StructureSettingsProfile(molecule, self.registry)
        profile.set_section_scope(section_key, SettingScope.STRUCTURE)
        copied: dict[str, Any] = {}
        for key in self.registry.keys_for_section(section_key):
            if preserve_existing and profile.has(key):
                copied[key] = profile.get(key)
                continue
            copied[key] = profile.set(key, self.runtime_settings.get(key, self.persistent.get(key)))
        categories = invalidation_categories_for_settings(self.registry.keys_for_section(section_key), self.registry)
        if categories:
            mark_molecule_dirty(molecule, categories)
        return copied

    def disable_structure_override(self, molecule: Molecule, section_key: str) -> SettingScope:
        scope = StructureSettingsProfile(molecule, self.registry).set_section_scope(section_key, SettingScope.RUNTIME)
        categories = invalidation_categories_for_settings(self.registry.keys_for_section(section_key), self.registry)
        if categories:
            mark_molecule_dirty(molecule, categories)
        return scope

    def reset_section_to_persistent(self, section_key: str, *, target: SettingsWriteTarget | str, molecule: Molecule | None = None) -> dict[str, Any]:
        values = self.persistent.values_for_section(section_key)
        return self.write_section(section_key, values, target=target, molecule=molecule)
