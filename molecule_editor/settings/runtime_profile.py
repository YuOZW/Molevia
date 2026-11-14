from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from molecule_editor.core.preferences import MoleviaPreferences
from molecule_editor.settings.persistent_profile import PersistentSettingsProfile
from molecule_editor.settings.registry import SettingsRegistry, DEFAULT_SETTINGS_REGISTRY


@dataclass
class GlobalRuntimeSettings:
    """Session-wide settings profile initialized from persistent defaults."""

    values: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_preferences(cls, preferences: MoleviaPreferences, registry: SettingsRegistry | None = None) -> "GlobalRuntimeSettings":
        registry = registry or DEFAULT_SETTINGS_REGISTRY
        persistent = PersistentSettingsProfile(preferences, registry)
        return cls({key: persistent.get(key) for key in registry.settings})

    @classmethod
    def from_app_settings(cls, app_settings, registry: SettingsRegistry | None = None) -> "GlobalRuntimeSettings":
        """Compatibility wrapper for pre-1.2.83 tests/plugins."""
        return cls.from_preferences(PersistentSettingsProfile(app_settings, registry).preferences, registry)

    def get(self, key: str, default: Any = None) -> Any:
        return self.values.get(key, default)

    def set(self, key: str, value: Any, registry: SettingsRegistry | None = None) -> Any:
        registry = registry or DEFAULT_SETTINGS_REGISTRY
        definition = registry.get(key)
        normalized = definition.normalize(value)
        self.values[key] = normalized
        return normalized

    def reset_section_from_persistent(self, section_key: str, preferences, registry: SettingsRegistry | None = None) -> dict[str, Any]:
        registry = registry or DEFAULT_SETTINGS_REGISTRY
        persistent = PersistentSettingsProfile(preferences, registry)
        updated: dict[str, Any] = {}
        for key in registry.keys_for_section(section_key):
            updated[key] = self.set(key, persistent.get(key), registry)
        return updated

    def copy_section(self, section_key: str, registry: SettingsRegistry | None = None) -> dict[str, Any]:
        registry = registry or DEFAULT_SETTINGS_REGISTRY
        return {key: self.get(key, registry.get(key).default_value) for key in registry.keys_for_section(section_key)}
