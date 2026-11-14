from molecule_editor.config.app_settings import AppSettings
from molecule_editor.config.preferences_store import apply_preferences_to_app_settings, preferences_from_app_settings
from molecule_editor.core.preferences import MoleviaPreferences


def test_app_settings_legacy_values_map_into_schema_v3_without_losing_other_categories():
    legacy = AppSettings(
        default_display_mode="Space-filling",
        rotation_sensitivity=6.5,
        builder_template_path="custom.json",
        high_quality_image_scale=5,
    )
    base = MoleviaPreferences.from_dict({"program_paths": {"xtb_command": "special-xtb"}})
    prefs = preferences_from_app_settings(legacy, base=base)
    assert prefs.visual.display_mode == "Space-filling"
    assert prefs.visual.rotation_sensitivity == 6.5
    assert prefs.builder.template_path == "custom.json"
    assert prefs.visual_output.image_scale == 5
    assert prefs.program_paths.xtb_command == "special-xtb"


def test_schema_v3_can_still_feed_scoped_appsettings_compatibility_view():
    prefs = MoleviaPreferences.from_dict({
        "visual": {"display_mode": "Ball-and-stick", "wheel_zoom_factor": 1.08},
        "general": {"vtk_prewarm_policy": "idle"},
    })
    legacy = apply_preferences_to_app_settings(prefs, AppSettings())
    assert legacy.default_display_mode == "Ball-and-stick"
    assert legacy.vtk_prewarm_policy == "idle"
