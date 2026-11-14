from __future__ import annotations

from typing import Any

from molecule_editor.core.models import Molecule
from molecule_editor.settings.migration import legacy_value_for_setting, migrate_legacy_structure_settings
from molecule_editor.settings.persistent_profile import PersistentSettingsProfile
from molecule_editor.settings.registry import SettingsRegistry, DEFAULT_SETTINGS_REGISTRY
from molecule_editor.settings.runtime_profile import GlobalRuntimeSettings
from molecule_editor.settings.scopes import SettingScope
from molecule_editor.settings.structure_profile import StructureSettingsProfile


class SettingsResolver:
    """Resolve effective settings from persistent, runtime, and structure scopes."""

    def __init__(self, preferences, runtime_settings: GlobalRuntimeSettings, registry: SettingsRegistry | None = None, *, persistent_profile: PersistentSettingsProfile | None = None) -> None:
        self.runtime_settings = runtime_settings
        self.registry = registry or DEFAULT_SETTINGS_REGISTRY
        self.persistent = persistent_profile or PersistentSettingsProfile(preferences, self.registry)

    @property
    def preferences(self):  # noqa: ANN201
        return self.persistent.preferences

    def section_scope(self, molecule: Molecule | None, section_key: str) -> SettingScope:
        if molecule is None:
            return SettingScope.RUNTIME
        migrate_legacy_structure_settings(molecule, self.registry, force=False)
        return StructureSettingsProfile(molecule, self.registry).get_section_scope(section_key)

    def resolve(self, key: str, molecule: Molecule | None = None) -> Any:
        definition = self.registry.get(key)
        section_key = definition.section
        scope = self.section_scope(molecule, section_key)
        if scope is SettingScope.STRUCTURE and molecule is not None:
            profile = StructureSettingsProfile(molecule, self.registry)
            if profile.has(key):
                try:
                    return definition.normalize(profile.get(key), molecule)
                except Exception:
                    pass
            has_legacy, legacy_value = legacy_value_for_setting(molecule, key, self.registry)
            if has_legacy:
                return legacy_value
            runtime_value = self.runtime_settings.get(key, None)
            if runtime_value is not None:
                try:
                    return definition.normalize(runtime_value, molecule)
                except Exception:
                    pass
            return definition.normalize(self.persistent.get(key), molecule)
        if scope is SettingScope.RUNTIME:
            has_legacy, legacy_value = legacy_value_for_setting(molecule, key, self.registry)
            if has_legacy:
                return legacy_value
            runtime_value = self.runtime_settings.get(key, None)
            if runtime_value is not None:
                try:
                    return definition.normalize(runtime_value, molecule)
                except Exception:
                    pass
            return definition.normalize(self.persistent.get(key), molecule)
        return definition.normalize(self.persistent.get(key), molecule)

    def resolve_section(self, section_key: str, molecule: Molecule | None = None) -> dict[str, Any]:
        return {key: self.resolve(key, molecule) for key in self.registry.keys_for_section(section_key)}
