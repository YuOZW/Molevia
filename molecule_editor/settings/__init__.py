from __future__ import annotations

"""Public settings API with lazy attribute resolution.

Importing :mod:`molecule_editor.settings` is part of MainWindow class
resolution.  Concrete settings modules are therefore loaded only when a public
symbol is first requested.
"""

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "DisplayGeometryCacheKey": ("molecule_editor.settings.cache_keys", "DisplayGeometryCacheKey"),
    "SettingDefinition": ("molecule_editor.settings.definitions", "SettingDefinition"),
    "SettingSectionDefinition": ("molecule_editor.settings.definitions", "SettingSectionDefinition"),
    "DirtyState": ("molecule_editor.settings.dirty", "DirtyState"),
    "clear_molecule_dirty": ("molecule_editor.settings.dirty", "clear_molecule_dirty"),
    "invalidation_categories_for_settings": ("molecule_editor.settings.dirty", "invalidation_categories_for_settings"),
    "mark_molecule_dirty": ("molecule_editor.settings.dirty", "mark_molecule_dirty"),
    "display_geometry_cache_diagnostics_text": ("molecule_editor.settings.diagnostics", "display_geometry_cache_diagnostics_text"),
    "settings_diagnostics_text": ("molecule_editor.settings.diagnostics", "settings_diagnostics_text"),
    "DisplayGeometry": ("molecule_editor.settings.display_geometry_cache", "DisplayGeometry"),
    "DisplayGeometryCache": ("molecule_editor.settings.display_geometry_cache", "DisplayGeometryCache"),
    "DisplayGeometryCacheDiagnostics": ("molecule_editor.settings.display_geometry_cache", "DisplayGeometryCacheDiagnostics"),
    "clone_molecule_geometry": ("molecule_editor.settings.display_geometry_cache", "clone_molecule_geometry"),
    "PersistentSettingsProfile": ("molecule_editor.settings.persistent_profile", "PersistentSettingsProfile"),
    "DEFAULT_SETTINGS_REGISTRY": ("molecule_editor.settings.registry", "DEFAULT_SETTINGS_REGISTRY"),
    "SettingsRegistry": ("molecule_editor.settings.registry", "SettingsRegistry"),
    "create_default_settings_registry": ("molecule_editor.settings.registry", "create_default_settings_registry"),
    "SettingsResolver": ("molecule_editor.settings.resolver", "SettingsResolver"),
    "GlobalRuntimeSettings": ("molecule_editor.settings.runtime_profile", "GlobalRuntimeSettings"),
    "SettingScope": ("molecule_editor.settings.scopes", "SettingScope"),
    "SettingsWriteTarget": ("molecule_editor.settings.scopes", "SettingsWriteTarget"),
    "StructureSettingsProfile": ("molecule_editor.settings.structure_profile", "StructureSettingsProfile"),
    "SettingsWriter": ("molecule_editor.settings.writer", "SettingsWriter"),
}

__all__ = tuple(_EXPORTS)


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute_name = target
    value = getattr(import_module(module_name), attribute_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
