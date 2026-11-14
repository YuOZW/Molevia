from molecule_editor.config.app_settings import AppSettings
from molecule_editor.config.preferences_store import load_startup_preferences
from molecule_editor.core.preferences import MoleviaPreferences, VisualPreferences, save_preferences


def test_startup_migrates_legacy_flat_settings_only_when_canonical_file_is_missing(tmp_path, monkeypatch):
    target = tmp_path / "preferences.json"
    legacy = AppSettings(default_color_mode="Monochrome", rotation_sensitivity=7.25)
    monkeypatch.setattr("molecule_editor.config.app_settings.load_legacy_app_settings", lambda: legacy)

    migrated = load_startup_preferences(path=target)
    assert migrated.visual.color_mode == "Monochrome"
    assert migrated.visual.rotation_sensitivity == 7.25
    assert target.exists()

    canonical = MoleviaPreferences(visual=VisualPreferences(color_mode="Default", rotation_sensitivity=2.5))
    save_preferences(target, canonical)
    monkeypatch.setattr(
        "molecule_editor.config.app_settings.load_legacy_app_settings",
        lambda: AppSettings(default_color_mode="Monochrome", rotation_sensitivity=9.0),
    )
    loaded = load_startup_preferences(path=target)
    assert loaded.visual.color_mode == "Default"
    assert loaded.visual.rotation_sensitivity == 2.5
