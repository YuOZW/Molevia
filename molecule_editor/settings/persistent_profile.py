from __future__ import annotations

"""Canonical persistent layer for scoped settings.

Runtime/scoped settings resolve persistent fallbacks from ``MoleviaPreferences``.
Legacy ``AppSettings`` objects are accepted only as a compatibility input for old
plugins/tests and are converted immediately; new runtime code must pass the
canonical preferences object.
"""

from dataclasses import is_dataclass, replace
from typing import Any

from molecule_editor.core.preferences import MoleviaPreferences
from molecule_editor.settings.registry import SettingsRegistry, DEFAULT_SETTINGS_REGISTRY


def _coerce_preferences(value: object) -> MoleviaPreferences:
    if isinstance(value, MoleviaPreferences):
        return value.normalized()
    # Late import keeps the canonical settings foundation independent of the
    # legacy compatibility module during normal startup.
    from molecule_editor.config.preferences_store import preferences_from_app_settings
    return preferences_from_app_settings(value).normalized()


def _get_path(root: object, path: str) -> Any:
    current = root
    for part in path.split('.'):
        current = getattr(current, part)
    return current


def _replace_path(root: object, path: str, value: Any):
    parts = path.split('.')
    if not parts:
        return root
    head = parts[0]
    if len(parts) == 1:
        return replace(root, **{head: value})
    child = getattr(root, head)
    updated_child = _replace_path(child, '.'.join(parts[1:]), value)
    return replace(root, **{head: updated_child})


class PersistentSettingsProfile:
    """Resolve registry persistent values from canonical Preferences."""

    def __init__(self, preferences: MoleviaPreferences | object, registry: SettingsRegistry | None = None) -> None:
        self._legacy_app_settings = None if isinstance(preferences, MoleviaPreferences) else preferences
        self.preferences = _coerce_preferences(preferences)
        self.registry = registry or DEFAULT_SETTINGS_REGISTRY

    def replace_preferences(self, preferences: MoleviaPreferences) -> MoleviaPreferences:
        self.preferences = preferences.normalized()
        return self.preferences

    def app_settings_key_map(self) -> dict[str, str]:
        """Legacy AppSettings attribute -> registry-key map for compatibility tooling."""
        mapping: dict[str, str] = {}
        for key, definition in self.registry.settings.items():
            if definition.persistent_attr:
                mapping.setdefault(definition.persistent_attr, key)
        return mapping

    def preference_path_map(self) -> dict[str, str]:
        return {
            key: definition.persistent_path
            for key, definition in self.registry.settings.items()
            if definition.persistent_path
        }

    def has_persistent_storage(self, key: str) -> bool:
        return bool(self.registry.get(key).persistent_path)

    def keys_with_persistent_storage(self, section_key: str | None = None) -> tuple[str, ...]:
        keys = self.registry.keys_for_section(section_key) if section_key is not None else tuple(self.registry.settings)
        return tuple(key for key in keys if self.has_persistent_storage(key))

    def get(self, key: str) -> Any:
        definition = self.registry.get(key)
        path = definition.persistent_path
        if path:
            try:
                return definition.normalize(_get_path(self.preferences, path))
            except (AttributeError, TypeError, ValueError):
                pass
        return definition.default_value

    def set(self, key: str, value: Any, *, save: bool = False) -> Any:
        definition = self.registry.get(key)
        path = definition.persistent_path
        if not path:
            raise KeyError(f"Setting {key!r} has no persistent MoleviaPreferences path")
        normalized = definition.normalize(value)
        self.preferences = _replace_path(self.preferences, path, normalized).normalized()
        legacy_attr = definition.persistent_attr
        if self._legacy_app_settings is not None and legacy_attr and hasattr(self._legacy_app_settings, legacy_attr):
            setattr(self._legacy_app_settings, legacy_attr, normalized)
        if save:
            from molecule_editor.config.preferences_store import save_preferences_with_legacy_mirror
            save_preferences_with_legacy_mirror(self.preferences)
        return normalized

    def values_for_section(self, section_key: str) -> dict[str, Any]:
        return {key: self.get(key) for key in self.registry.keys_for_section(section_key)}
