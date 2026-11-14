from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_current_settings_docs_name_preferences_json_as_persistent_layer():
    scoped = (ROOT / "docs" / "reference" / "settings" / "scoped_settings_design.md").read_text(encoding="utf-8")
    ui = (ROOT / "docs" / "reference" / "settings" / "user_settings_ui.md").read_text(encoding="utf-8")
    assert "Storage: `preferences.json`" in scoped
    assert "AppSettings remains a compatibility view" not in ui
    assert "編集 -> 環境設定..." in ui
    assert "Help -> Preferences" not in scoped + ui


def test_developer_rules_preserve_preferences_boundaries():
    text = (ROOT / "docs" / "developer" / "development.md").read_text(encoding="utf-8")
    for phrase in (
        "MoleviaPreferences",
        "UI state",
        "structure-specific",
        "shared file-dialog helper",
        "heavy numerical",
    ):
        assert phrase in text
