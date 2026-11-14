from molecule_editor.config.app_settings import AppSettings
from molecule_editor.core.preferences import MoleviaPreferences, load_preferences, save_preferences


def test_molevia_preferences_roundtrip(tmp_path) -> None:
    prefs = MoleviaPreferences()
    path = tmp_path / "prefs.json"
    save_preferences(path, prefs)
    loaded = load_preferences(path)
    assert loaded == prefs
    assert loaded.visual_output.startup_visual_preset == "gaussview"
    assert loaded.crystal_display.default_packing_mode == "asymmetric"
    assert loaded.schema_version == 3
    assert loaded.program_paths.xtb_command == "xtb"
    assert loaded.volume_defaults.memory_warning_mib == 512


def test_preferences_ignore_unknown_fields() -> None:
    data = {
        "schema_version": 1,
        "file_loading": {"keep_sdf_properties": False, "unknown": 123},
        "visual_output": {"image_scale": 5},
    }
    prefs = MoleviaPreferences.from_dict(data)
    assert prefs.file_loading.keep_sdf_properties is False
    assert prefs.visual_output.image_scale == 5


def test_app_settings_stage10_fields_roundtrip() -> None:
    settings = AppSettings(default_visual_preset="publication", builder_template_path="templates", crystal_default_packing_mode="packing_2x2x2", high_quality_image_scale=5)
    loaded = AppSettings.from_dict(settings.to_dict())
    assert loaded.default_visual_preset == "publication"
    assert loaded.builder_template_path == "templates"
    assert loaded.crystal_default_packing_mode == "packing_2x2x2"
    assert loaded.high_quality_image_scale == 5


def test_preferences_migrate_schema_v1() -> None:
    from molecule_editor.core.preferences import migrate_preferences_dict

    old = {"schema_version": 1, "high_quality_image_scale": 4, "visual_output": {}}
    migrated = migrate_preferences_dict(old)
    assert migrated["schema_version"] == 3
    assert migrated["visual_output"]["image_scale"] == 4
    assert "program_paths" in migrated
