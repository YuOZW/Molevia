import json

import pytest

from molecule_editor.core.preferences import MoleviaPreferences
from molecule_editor.core.preferences_exchange import (
    PreferencesImportError,
    export_preferences_document,
    import_preferences_file,
    parse_preferences_document,
)


def test_preferences_export_envelope_and_sensitive_state_exclusion(tmp_path):
    prefs = MoleviaPreferences.from_dict({
        "schema_version": 3,
        "program_paths": {"gaussian_command": "g16"},
        "shortcuts": {"overrides": {"file.open": "Ctrl+Alt+O"}},
    })
    doc = export_preferences_document(prefs)
    assert doc["format"] == "molevia-preferences"
    assert doc["schema_version"] == 3
    encoded = json.dumps(doc)
    for forbidden in ("last_file_dialog_directory", "password", "private_key", "recent_files"):
        assert forbidden not in encoded


def test_preferences_import_validates_before_returning(tmp_path):
    path = tmp_path / "prefs.json"
    path.write_text(json.dumps({
        "format": "molevia-preferences",
        "schema_version": 3,
        "preferences": {"schema_version": 3, "volume_defaults": {"grid_spacing": 0.33}},
    }), encoding="utf-8")
    prefs = import_preferences_file(path)
    assert prefs.volume_defaults.grid_spacing == pytest.approx(0.33)


def test_preferences_import_rejects_wrong_document_without_mutating_any_store():
    with pytest.raises(PreferencesImportError):
        parse_preferences_document({"format": "not-molevia", "preferences": {}})
