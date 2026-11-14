from __future__ import annotations

from typing import Any

from molecule_editor.core.models import Molecule
from molecule_editor.settings.registry import SettingsRegistry, DEFAULT_SETTINGS_REGISTRY
from molecule_editor.settings.scopes import SettingScope

SETTINGS_SCOPE_METADATA_KEY = "settings_scope"
STRUCTURE_SETTINGS_METADATA_KEY = "structure_settings"
DIRTY_SETTINGS_METADATA_KEY = "settings_dirty_categories"

SETTINGS_SCHEMA_VERSION = 1
SETTINGS_SCOPE_SCHEMA_VERSION_METADATA_KEY = "settings_scope_schema_version"
STRUCTURE_SETTINGS_SCHEMA_VERSION_METADATA_KEY = "structure_settings_schema_version"
SETTINGS_MIGRATION_METADATA_KEY = "settings_migration"



class StructureSettingsProfile:
    """Read/write helper for per-molecule scoped settings metadata."""

    def __init__(self, molecule: Molecule, registry: SettingsRegistry | None = None) -> None:
        self.molecule = molecule
        self.registry = registry or DEFAULT_SETTINGS_REGISTRY

    @property
    def metadata(self) -> dict[str, Any]:
        if self.molecule.metadata is None:
            self.molecule.metadata = {}
        return self.molecule.metadata

    def _set_scope_schema_version(self) -> None:
        self.metadata[SETTINGS_SCOPE_SCHEMA_VERSION_METADATA_KEY] = SETTINGS_SCHEMA_VERSION

    def _set_structure_settings_schema_version(self) -> None:
        self.metadata[STRUCTURE_SETTINGS_SCHEMA_VERSION_METADATA_KEY] = SETTINGS_SCHEMA_VERSION

    def scopes(self, *, create: bool = True) -> dict[str, str]:
        data = self.metadata.get(SETTINGS_SCOPE_METADATA_KEY)
        if isinstance(data, dict):
            return data
        if not create:
            return {}
        data = {}
        self.metadata[SETTINGS_SCOPE_METADATA_KEY] = data
        self._set_scope_schema_version()
        return data

    def values(self, *, create: bool = True) -> dict[str, Any]:
        data = self.metadata.get(STRUCTURE_SETTINGS_METADATA_KEY)
        if isinstance(data, dict):
            return data
        if not create:
            return {}
        data = {}
        self.metadata[STRUCTURE_SETTINGS_METADATA_KEY] = data
        self._set_structure_settings_schema_version()
        return data

    def get_section_scope(self, section_key: str, default: SettingScope = SettingScope.RUNTIME) -> SettingScope:
        return SettingScope.coerce(self.scopes(create=False).get(section_key), default)

    def set_section_scope(self, section_key: str, scope: SettingScope | str) -> SettingScope:
        coerced = SettingScope.coerce(scope)
        self.scopes()[section_key] = coerced.value
        self._set_scope_schema_version()
        return coerced

    def get(self, key: str, default: Any = None) -> Any:
        return self.values(create=False).get(key, default)

    def has(self, key: str) -> bool:
        return key in self.values(create=False)

    def set(self, key: str, value: Any) -> Any:
        definition = self.registry.get(key)
        normalized = definition.normalize(value, self.molecule)
        self.values()[key] = definition.to_storage(normalized)
        self._set_structure_settings_schema_version()
        return normalized

    def update_section(self, section_key: str, values: dict[str, Any]) -> dict[str, Any]:
        updated: dict[str, Any] = {}
        for key in self.registry.keys_for_section(section_key):
            if key in values:
                updated[key] = self.set(key, values[key])
        return updated

    def dirty_categories(self) -> set[str]:
        data = self.metadata.setdefault(DIRTY_SETTINGS_METADATA_KEY, [])
        if isinstance(data, set):
            return set(data)
        if isinstance(data, list):
            return {str(item) for item in data}
        return set()

    def set_dirty_categories(self, categories: set[str]) -> None:
        self.metadata[DIRTY_SETTINGS_METADATA_KEY] = sorted(str(item) for item in categories)
