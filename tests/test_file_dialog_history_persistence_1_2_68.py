from __future__ import annotations

from pathlib import Path

from molecule_editor.config.ui_state import get_last_file_dialog_directory, set_last_file_dialog_directory


def test_ui_state_path_can_be_overridden_without_touching_app_settings(monkeypatch, tmp_path: Path) -> None:
    ui_state_path = tmp_path / "ui-state.json"
    monkeypatch.setenv("MOLEVIA_UI_STATE_PATH", str(ui_state_path))
    folder = tmp_path / "work"
    folder.mkdir()

    set_last_file_dialog_directory(folder)

    assert ui_state_path.exists()
    assert get_last_file_dialog_directory() == str(folder)
    assert not (tmp_path / "app_settings.json").exists()
