from __future__ import annotations

"""Canonical persistent Preferences store and legacy AppSettings migration bridge."""

import os
from dataclasses import replace
from pathlib import Path

from molecule_editor.config.constants import DEFAULT_APP_SETTINGS_PATH
from molecule_editor.core.preferences import MoleviaPreferences, load_preferences, save_preferences


def default_preferences_path() -> Path:
    override = os.environ.get("MOLEVIA_PREFERENCES_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    return DEFAULT_APP_SETTINGS_PATH.with_name("preferences.json")


def preferences_from_app_settings(settings, *, base: MoleviaPreferences | None = None) -> MoleviaPreferences:
    """Convert the pre-1.2.75 flat settings object into canonical Preferences."""
    prefs = base or MoleviaPreferences()
    visual = replace(
        prefs.visual,
        display_mode=settings.default_display_mode,
        color_mode=settings.default_color_mode,
        style_mode=settings.default_style_mode,
        bond_order_display_mode=settings.default_bond_order_display_mode,
        auto_bond_order_inference=settings.auto_bond_order_inference,
        camera_projection_mode=settings.default_camera_projection_mode,
        outline_emphasis_enabled=settings.default_outline_emphasis_enabled,
        view_camera_policy=settings.view_camera_policy,
        rotation_sensitivity=settings.rotation_sensitivity,
        rotation_mouse_button=getattr(settings, "rotation_mouse_button", "right"),
        visual_preset=settings.default_visual_preset,
    )
    general = replace(prefs.general, vtk_prewarm_policy=settings.vtk_prewarm_policy)
    builder = replace(prefs.builder, template_path=settings.builder_template_path)
    crystal = replace(prefs.crystal_display, default_packing_mode=settings.crystal_default_packing_mode)
    output = replace(prefs.visual_output, image_scale=settings.high_quality_image_scale)
    return replace(prefs, visual=visual, general=general, builder=builder, crystal_display=crystal, visual_output=output).normalized()


def apply_preferences_to_app_settings(preferences: MoleviaPreferences, settings):
    """Populate the deprecated AppSettings compatibility view."""
    prefs = preferences.normalized()
    v = prefs.visual
    settings.default_display_mode = v.display_mode
    settings.default_color_mode = v.color_mode
    settings.default_style_mode = v.style_mode
    settings.default_bond_order_display_mode = v.bond_order_display_mode
    settings.auto_bond_order_inference = v.auto_bond_order_inference
    settings.default_camera_projection_mode = v.camera_projection_mode
    settings.default_outline_emphasis_enabled = bool(v.outline_emphasis_enabled)
    settings.view_camera_policy = v.view_camera_policy
    settings.rotation_sensitivity = float(v.rotation_sensitivity)
    settings.rotation_mouse_button = str(v.rotation_mouse_button)
    settings.default_visual_preset = v.visual_preset
    settings.vtk_prewarm_policy = prefs.general.vtk_prewarm_policy
    settings.builder_template_path = prefs.builder.template_path
    settings.crystal_default_packing_mode = prefs.crystal_display.default_packing_mode
    settings.high_quality_image_scale = int(prefs.visual_output.image_scale)
    return settings


def app_settings_from_preferences(preferences: MoleviaPreferences):
    """Return an AppSettings object only for legacy plugin/test compatibility."""
    from molecule_editor.config.app_settings import AppSettings
    return apply_preferences_to_app_settings(preferences, AppSettings())


def load_canonical_preferences(*, legacy_settings=None, path: Path | None = None) -> MoleviaPreferences:
    target = Path(path) if path is not None else default_preferences_path()
    if target.exists():
        return load_preferences(target)
    if legacy_settings is not None:
        prefs = preferences_from_app_settings(legacy_settings)
        save_preferences(target, prefs)
        return prefs
    return MoleviaPreferences()


def load_startup_preferences(*, path: Path | None = None) -> MoleviaPreferences:
    """Load canonical Preferences, migrating the legacy flat file only if needed."""
    target = Path(path) if path is not None else default_preferences_path()
    if target.exists():
        return load_preferences(target)
    try:
        from molecule_editor.config.app_settings import load_legacy_app_settings
        legacy = load_legacy_app_settings()
    except Exception:
        legacy = None
    return load_canonical_preferences(legacy_settings=legacy, path=target)


def save_canonical_preferences(preferences: MoleviaPreferences, *, path: Path | None = None) -> None:
    save_preferences(Path(path) if path is not None else default_preferences_path(), preferences)


def save_preferences_with_legacy_mirror(preferences: MoleviaPreferences, *, path: Path | None = None) -> None:
    """Save canonical Preferences and refresh the read-only legacy mirror.

    The mirror exists only so older Molevia builds/external tooling can still
    inspect the former flat file during the beta-1.2 compatibility window.
    Runtime code never reads it when canonical Preferences exist.
    """
    prefs = preferences.normalized()
    save_canonical_preferences(prefs, path=path)
    try:
        from molecule_editor.config.app_settings import write_legacy_app_settings_mirror
        write_legacy_app_settings_mirror(app_settings_from_preferences(prefs))
    except Exception:
        # Failure to refresh a compatibility artifact must not prevent saving
        # the canonical user preferences.
        pass
