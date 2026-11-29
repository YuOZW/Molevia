from __future__ import annotations

from typing import Any

from molecule_editor.core.models import Molecule
from molecule_editor.settings.registry import SettingsRegistry, DEFAULT_SETTINGS_REGISTRY
from molecule_editor.settings.structure_profile import (
    SETTINGS_MIGRATION_METADATA_KEY,
    SETTINGS_SCHEMA_VERSION,
    SETTINGS_SCOPE_METADATA_KEY,
    STRUCTURE_SETTINGS_METADATA_KEY,
    StructureSettingsProfile,
)

# Legacy metadata keys used before the 3-layer settings foundation was
# introduced.  They are intentionally kept readable so old projects and display
# molecules can be opened without an eager metadata rewrite.
_OLD_TO_NEW_KEYS = {
    "crystal_display_mode": "crystal.display_mode",
    "crystal_raw_symmetry_expansion": "crystal.raw_asu_symmetry_expansion",
    "camera_projection_mode": "camera.projection_mode",
    "crystal_cell_visible": "crystal_overlay.cell_visible",
    "crystal_hbond_visible": "crystal_overlay.hbond_visible",
    "crystal_short_contact_visible": "crystal_overlay.short_contact_visible",
    "crystal_halogen_visible": "crystal_overlay.halogen_visible",
    "crystal_pi_visible": "crystal_overlay.pi_visible",
    "crystal_ch_pi_visible": "crystal_overlay.ch_pi_visible",
    "crystal_custom_contact_visible": "crystal_overlay.custom_contact_visible",
    "crystal_highlight_contact_visible": "crystal_overlay.highlight_contact_visible",
    "crystal_ellipsoid_visible": "crystal_overlay.ellipsoid_visible",
    "crystal_ellipsoid_probability": "crystal_overlay.ellipsoid_probability",
    "crystal_ellipsoid_style": "crystal_overlay.ellipsoid_style",
    "crystal_miller_plane_visible": "crystal_overlay.miller_plane_visible",
    "crystal_void_visible": "crystal_overlay.void_visible",
    "crystal_polyhedra_enabled": "crystal_overlay.polyhedra_enabled",
    "crystal_morphology_visible": "crystal_overlay.morphology_visible",
    "crystal_min_occupancy_filter": "crystal.min_occupancy_filter",
    "crystal_disorder_group_filters": "crystal.disorder_group_filters",
    "crystal_disorder_assembly_filters": "crystal.disorder_assembly_filters",
    "crystal_disorder_assembly_choices": "crystal.disorder_assembly_choices",
    "crystal_disorder_include_ungrouped": "crystal.disorder_include_ungrouped",
    "crystal_disorder_include_unassembled": "crystal.disorder_include_unassembled",
    "crystal_major_occupancy_only": "crystal.major_occupancy_only",
    "crystal_show_hidden_disorder_parts": "crystal.show_hidden_disorder_parts",
    "crystal_selected_disorder_component": "crystal.selected_disorder_component",
    "crystal_xrd_wavelength": "analysis.xrd_wavelength",
    "crystal_xrd_two_theta_max": "analysis.xrd_two_theta_max",
    "crystal_xrd_fwhm": "analysis.xrd_fwhm",
    "crystal_void_probe_radius": "analysis.void_probe_radius",
    "crystal_void_grid": "analysis.void_grid",
    "crystal_custom_contact_element1": "analysis.custom_contact_element1",
    "crystal_custom_contact_element2": "analysis.custom_contact_element2",
    "crystal_custom_contact_min": "analysis.custom_contact_min",
    "crystal_custom_contact_max": "analysis.custom_contact_max",
    "crystal_custom_contact_include_intra": "analysis.custom_contact_include_intra",
    "crystal_custom_contact_exclude_bonded": "analysis.custom_contact_exclude_bonded",
    "crystal_interaction_grow_radius": "analysis.interaction_grow_radius",
    "crystal_interaction_grow_generations": "analysis.interaction_grow_generations",
}
_NEW_TO_OLD_KEYS = {new_key: old_key for old_key, new_key in _OLD_TO_NEW_KEYS.items()}

# Results/large analysis products must never be copied into settings.
_LEGACY_RESULT_KEYS = frozenset(
    {
        "crystal_last_xrd_pattern",
        "crystal_last_void_estimate",
        "crystal_custom_contacts",
        "crystal_last_interactions",
        "crystal_last_motifs",
        "crystal_highlight_contacts",
    }
)

# These legacy keys are allowed as read-only effective values while a legacy
# molecule has not yet been explicitly migrated.  Analysis parameters keep the
# 1.1.59 behavior: they are copied only when an analysis override is enabled, so
# stale analysis conditions do not unexpectedly override global runtime settings.
_READONLY_LEGACY_EFFECTIVE_PREFIXES = ("crystal.", "crystal_overlay.", "camera.")


def _metadata(molecule: Molecule | None) -> dict[str, Any]:
    metadata = getattr(molecule, "metadata", None)
    return metadata if isinstance(metadata, dict) else {}


def _legacy_crystal_range(metadata: dict[str, Any]) -> Any:
    if "crystal_cell_ranges" in metadata:
        return metadata.get("crystal_cell_ranges")
    if "crystal_packing_counts" in metadata:
        try:
            counts = tuple(int(x) for x in metadata.get("crystal_packing_counts"))
            if len(counts) == 3:
                return tuple((0, max(0, count)) for count in counts)
        except Exception:
            return None
    return None


def _legacy_key_for_setting(key: str) -> str | None:
    if key == "crystal.packing_range":
        return "crystal_cell_ranges"
    return _NEW_TO_OLD_KEYS.get(key)


def legacy_value_for_setting(
    molecule: Molecule | None,
    key: str,
    registry: SettingsRegistry | None = None,
    *,
    readonly_effective: bool = True,
) -> tuple[bool, Any]:
    """Return a legacy metadata value for ``key`` without mutating metadata.

    The boolean indicates whether a usable legacy value was found.  Values are
    normalized through the registry so invalid old metadata falls back exactly as
    a normal settings value would.
    """
    metadata = _metadata(molecule)
    if not metadata:
        return False, None
    if readonly_effective and not key.startswith(_READONLY_LEGACY_EFFECTIVE_PREFIXES):
        return False, None
    registry = registry or DEFAULT_SETTINGS_REGISTRY
    definition = registry.get(key)
    if key == "crystal.packing_range":
        value = _legacy_crystal_range(metadata)
        if value is None:
            return False, None
        return True, definition.normalize(value, molecule)
    old_key = _legacy_key_for_setting(key)
    if old_key is None or old_key not in metadata or old_key in _LEGACY_RESULT_KEYS:
        return False, None
    return True, definition.normalize(metadata[old_key], molecule)


def _has_legacy_metadata(metadata: dict[str, Any]) -> bool:
    if any(key in metadata for key in _OLD_TO_NEW_KEYS):
        return True
    return _legacy_crystal_range(metadata) is not None


def _mark_migration(metadata: dict[str, Any], *, changed: bool) -> None:
    marker = metadata.get(SETTINGS_MIGRATION_METADATA_KEY)
    if not isinstance(marker, dict):
        marker = {}
        metadata[SETTINGS_MIGRATION_METADATA_KEY] = marker
    marker["schema_version"] = SETTINGS_SCHEMA_VERSION
    marker["legacy_metadata"] = bool(marker.get("legacy_metadata") or changed)


def migrate_legacy_structure_settings(molecule: Molecule, registry: SettingsRegistry | None = None, *, force: bool = True) -> bool:
    """Copy known legacy metadata into the new structure settings schema.

    The migration is lazy and non-destructive: old keys remain in metadata for
    compatibility.  Non-forced calls must not create ``structure_settings`` just
    because a molecule is displayed or a resolver reads a value.  Legacy values
    are copied only when structure settings already exist, a section is already
    scoped to ``structure``, or the caller explicitly requests migration with
    ``force=True`` while enabling a structure override.
    """
    registry = registry or DEFAULT_SETTINGS_REGISTRY
    metadata = _metadata(molecule)
    if not metadata:
        return False
    scope_data = metadata.get(SETTINGS_SCOPE_METADATA_KEY)
    value_data = metadata.get(STRUCTURE_SETTINGS_METADATA_KEY)
    has_structure_scope = isinstance(scope_data, dict) and any(str(value) == "structure" for value in scope_data.values())
    has_structure_values = isinstance(value_data, dict) and bool(value_data)
    if not force and not has_structure_scope and not has_structure_values:
        return False

    profile = StructureSettingsProfile(molecule, registry)
    changed = False

    for old_key, new_key in _OLD_TO_NEW_KEYS.items():
        if old_key in _LEGACY_RESULT_KEYS:
            continue
        if old_key in metadata and not profile.has(new_key):
            try:
                profile.set(new_key, metadata[old_key])
                changed = True
            except Exception:
                pass

    if not profile.has("crystal.packing_range"):
        value = _legacy_crystal_range(metadata)
        if value is not None:
            try:
                profile.set("crystal.packing_range", value)
                changed = True
            except Exception:
                pass

    if changed or _has_legacy_metadata(metadata):
        _mark_migration(metadata, changed=changed)

    # Do not switch scopes implicitly.  Legacy values are copied so enabling a
    # structure override can restore them, but newly loaded structures should
    # still follow runtime settings until the user explicitly enables individual
    # settings for that section.
    return changed


__all__ = [
    "legacy_value_for_setting",
    "migrate_legacy_structure_settings",
]
