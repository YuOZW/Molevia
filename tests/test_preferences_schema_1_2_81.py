from molecule_editor.core.preferences import MoleviaPreferences, PREFERENCES_SCHEMA_VERSION


def test_preferences_schema_is_v3_and_roundtrips():
    prefs = MoleviaPreferences.from_dict({
        "schema_version": 2,
        "program_paths": {"xtb_command": "custom-xtb"},
        "shortcuts": {"overrides": {"file.open": "Ctrl+Alt+O"}},
    })
    assert PREFERENCES_SCHEMA_VERSION == 3
    assert prefs.schema_version == 3
    assert prefs.program_paths.xtb_command == "custom-xtb"
    assert prefs.shortcuts.overrides["file.open"] == "Ctrl+Alt+O"
    assert MoleviaPreferences.from_dict(prefs.to_dict()) == prefs


def test_preferences_schema_does_not_contain_ui_history():
    data = MoleviaPreferences().to_dict()
    text = repr(data)
    assert "last_file_dialog_directory" not in text
    assert "window_geometry" not in text
    assert "last_selected_item" not in text
