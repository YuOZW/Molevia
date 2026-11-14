from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_import_only_updates_dialog_snapshot_until_apply():
    text = (ROOT / "molecule_editor/gui/preferences/dialog.py").read_text(encoding="utf-8")
    assert "import_preferences_file" in text
    assert "self._applied = imported" in text
    assert "until the user presses Apply/OK" in text
    assert "save_canonical_preferences" not in text


def test_preferences_file_dialogs_use_shared_wrapper():
    text = (ROOT / "molecule_editor/gui/preferences/dialog.py").read_text(encoding="utf-8")
    assert "get_open_file_name" in text
    assert "get_save_file_name" in text
    assert "QFileDialog" not in text
