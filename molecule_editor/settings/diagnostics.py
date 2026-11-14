from __future__ import annotations

"""Text diagnostics for scoped settings and DisplayGeometry cache state.

The functions in this module intentionally do not import Qt.  GUI actions can
show the returned text, while tests and command-line tools can validate the
same diagnostics without creating widgets or opening modal dialogs.
"""

from typing import Any

from molecule_editor.core.models import Molecule
from molecule_editor.settings.display_geometry_cache import DisplayGeometryCache
from molecule_editor.settings.persistent_profile import PersistentSettingsProfile
from molecule_editor.settings.registry import DEFAULT_SETTINGS_REGISTRY, SettingsRegistry
from molecule_editor.settings.resolver import SettingsResolver
from molecule_editor.settings.runtime_profile import GlobalRuntimeSettings
from molecule_editor.settings.structure_profile import (
    DIRTY_SETTINGS_METADATA_KEY,
    SETTINGS_MIGRATION_METADATA_KEY,
    SETTINGS_SCOPE_METADATA_KEY,
    SETTINGS_SCOPE_SCHEMA_VERSION_METADATA_KEY,
    STRUCTURE_SETTINGS_METADATA_KEY,
    STRUCTURE_SETTINGS_SCHEMA_VERSION_METADATA_KEY,
    StructureSettingsProfile,
)


def _format_value(value: Any) -> str:
    return repr(value)


def _metadata(molecule: Molecule | None) -> dict[str, Any]:
    metadata = getattr(molecule, "metadata", None)
    return metadata if isinstance(metadata, dict) else {}


def _append_section_values(lines: list[str], title: str, values: dict[str, Any]) -> None:
    lines.append(title)
    if not values:
        lines.append("  none")
        return
    for key in sorted(values):
        lines.append(f"  {key} = {_format_value(values[key])}")


def settings_diagnostics_text(
    *,
    runtime_settings: GlobalRuntimeSettings,
    preferences=None,
    app_settings=None,
    resolver: SettingsResolver | None = None,
    molecule: Molecule | None = None,
    registry: SettingsRegistry | None = None,
) -> str:
    """Return a copyable diagnostics report for scoped settings.

    The report covers the active structure's effective values, section scopes,
    runtime profile, persistent profile, structure override keys, dirty
    categories, and migration/schema metadata.  It must remain read-only: merely
    generating diagnostics should not create ``structure_settings`` or
    ``settings_scope`` metadata for runtime-scoped molecules.
    """

    registry = registry or DEFAULT_SETTINGS_REGISTRY
    persistent_source = preferences if preferences is not None else app_settings
    if persistent_source is None:
        from molecule_editor.core.preferences import MoleviaPreferences
        persistent_source = MoleviaPreferences()
    resolver = resolver or SettingsResolver(persistent_source, runtime_settings, registry)
    persistent = PersistentSettingsProfile(persistent_source, registry)
    metadata = _metadata(molecule)
    structure_profile = StructureSettingsProfile(molecule, registry) if molecule is not None else None

    name = "<none>" if molecule is None else (molecule.name or "<unnamed>")
    lines: list[str] = ["Molevia settings diagnostics", f"Active structure: {name}"]

    lines.append("")
    lines.append("Sections")
    for section in registry.iter_sections():
        enabled = section.is_enabled_for(molecule)
        if structure_profile is None:
            scope = "runtime"
        else:
            scope = resolver.section_scope(molecule, section.key).value
        lines.append(f"  {section.key}: scope={scope}, enabled={str(enabled).lower()}, label={section.label}")

    lines.append("")
    lines.append("Effective settings")
    for section in registry.iter_sections():
        lines.append(f"  [{section.key}]")
        for key in section.setting_keys:
            lines.append(f"    {key} = {_format_value(resolver.resolve(key, molecule))}")

    runtime_values = {key: runtime_settings.get(key, registry.get(key).default_value) for key in registry.settings}
    persistent_values = {key: persistent.get(key) for key in registry.settings}
    structure_values = metadata.get(STRUCTURE_SETTINGS_METADATA_KEY)
    structure_scope = metadata.get(SETTINGS_SCOPE_METADATA_KEY)

    lines.append("")
    _append_section_values(lines, "Runtime settings", runtime_values)
    lines.append("")
    _append_section_values(lines, "Persistent settings", persistent_values)
    lines.append("")

    if isinstance(structure_values, dict) and structure_values:
        _append_section_values(lines, "Structure override keys", structure_values)
    else:
        lines.append("Structure override keys: none")

    lines.append("")
    if isinstance(structure_scope, dict) and structure_scope:
        _append_section_values(lines, "Section scope metadata", {str(k): v for k, v in structure_scope.items()})
    else:
        lines.append("Section scope metadata: none")

    dirty = metadata.get(DIRTY_SETTINGS_METADATA_KEY)
    if isinstance(dirty, (list, tuple, set)) and dirty:
        dirty_values = sorted(str(item) for item in dirty)
        lines.append(f"{DIRTY_SETTINGS_METADATA_KEY}: {dirty_values!r}")
    else:
        lines.append(f"{DIRTY_SETTINGS_METADATA_KEY}: none")

    lines.append("")
    lines.append("Schema / migration")
    lines.append(f"  {SETTINGS_SCOPE_SCHEMA_VERSION_METADATA_KEY} = {_format_value(metadata.get(SETTINGS_SCOPE_SCHEMA_VERSION_METADATA_KEY))}")
    lines.append(f"  {STRUCTURE_SETTINGS_SCHEMA_VERSION_METADATA_KEY} = {_format_value(metadata.get(STRUCTURE_SETTINGS_SCHEMA_VERSION_METADATA_KEY))}")
    lines.append(f"  {SETTINGS_MIGRATION_METADATA_KEY} = {_format_value(metadata.get(SETTINGS_MIGRATION_METADATA_KEY))}")
    return "\n".join(lines)


def display_geometry_cache_diagnostics_text(cache: DisplayGeometryCache | None) -> str:
    """Return a detailed DisplayGeometry cache diagnostics report."""

    if cache is None:
        return "DisplayGeometry cache diagnostics\nentries: 0\nentry keys: none"
    diag = cache.diagnostics()
    max_entries = "unlimited" if diag.max_entries is None else str(diag.max_entries)
    max_per_source = "unlimited" if diag.max_entries_per_source is None else str(diag.max_entries_per_source)
    max_bytes = "unlimited" if diag.max_estimated_bytes is None else str(diag.max_estimated_bytes)
    lines = [
        "DisplayGeometry cache diagnostics",
        f"entries: {diag.entries}",
        f"max_entries: {max_entries}",
        f"max_entries_per_source: {max_per_source}",
        f"estimated_bytes: {diag.estimated_bytes}",
        f"max_estimated_bytes: {max_bytes}",
        f"hits: {diag.hits}",
        f"misses: {diag.misses}",
        f"stores: {diag.stores}",
        f"evictions: {diag.evictions}",
        f"hit_rate: {diag.hit_rate:.1%}",
    ]

    items = getattr(cache, "_items", None)
    if not items:
        lines.append("entry keys: none")
        return "\n".join(lines)

    lines.append("entry keys:")
    for index, (key, item) in enumerate(items.items(), start=1):
        lines.append(
            "  "
            f"{index}. source={key.source_structure_id!r}, mode={key.crystal_display_mode!r}, "
            f"revision={key.structure_revision}, atoms={item.atom_count}, bonds={item.bond_count}, "
            f"estimated_bytes={item.estimated_bytes}, range={key.packing_range!r}, "
            f"raw_asu={key.raw_asu_symmetry}, preserving={key.molecule_preserving_packing}"
        )
    return "\n".join(lines)


__all__ = ["display_geometry_cache_diagnostics_text", "settings_diagnostics_text"]
