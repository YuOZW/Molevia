from __future__ import annotations

import json
from pathlib import Path

from molecule_editor.config.ui_state import (
    get_last_file_dialog_directory,
    load_ui_state,
    set_last_file_dialog_directory,
)
from molecule_editor.gui.file_dialogs import get_open_file_names, get_save_file_name


def _state_path(monkeypatch, tmp_path: Path) -> Path:
    path = tmp_path / "state" / "ui_state.json"
    monkeypatch.setenv("MOLEVIA_UI_STATE_PATH", str(path))
    return path


def test_file_dialog_history_persists_across_reload(monkeypatch, tmp_path: Path) -> None:
    state_path = _state_path(monkeypatch, tmp_path)
    folder = tmp_path / "project_a"
    folder.mkdir()

    assert get_last_file_dialog_directory() == ""
    set_last_file_dialog_directory(folder)

    assert state_path.exists()
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    assert payload["last_file_dialog_directory"] == str(folder)
    assert load_ui_state().last_file_dialog_directory == str(folder)
    assert get_last_file_dialog_directory() == str(folder)


def test_invalid_stored_directory_falls_back_safely(monkeypatch, tmp_path: Path) -> None:
    _state_path(monkeypatch, tmp_path)
    missing = tmp_path / "removed"
    set_last_file_dialog_directory(missing)

    assert load_ui_state().last_file_dialog_directory == str(missing)
    assert get_last_file_dialog_directory() == ""


def test_open_and_save_share_one_last_directory(monkeypatch, tmp_path: Path) -> None:
    _state_path(monkeypatch, tmp_path)
    folder_a = tmp_path / "A"
    folder_b = tmp_path / "B"
    folder_a.mkdir()
    folder_b.mkdir()
    opened = folder_a / "sample.log"
    saved = folder_b / "optimized.xyz"
    seen: list[tuple[str, str]] = []

    def fake_open(parent, title, initial, file_filter):
        seen.append(("open", initial))
        return [str(opened)], file_filter

    paths, _ = get_open_file_names(None, title="Open", file_filter="All (*)", dialog_getter=fake_open)
    assert paths == [str(opened)]
    assert get_last_file_dialog_directory() == str(folder_a)

    def fake_save(parent, title, initial, file_filter):
        seen.append(("save", initial))
        return str(saved), file_filter

    path, _ = get_save_file_name(
        None,
        title="Save",
        suggested_name="optimized.xyz",
        file_filter="All (*)",
        dialog_getter=fake_save,
    )
    assert path == str(saved)
    assert seen == [
        ("open", ""),
        ("save", str(folder_a / "optimized.xyz")),
    ]
    assert get_last_file_dialog_directory() == str(folder_b)

    next_seen: list[str] = []

    def fake_next_open(parent, title, initial, file_filter):
        next_seen.append(initial)
        return [], file_filter

    get_open_file_names(None, title="Open", file_filter="All (*)", dialog_getter=fake_next_open)
    assert next_seen == [str(folder_b)]


def test_cancel_does_not_change_shared_history(monkeypatch, tmp_path: Path) -> None:
    _state_path(monkeypatch, tmp_path)
    folder = tmp_path / "kept"
    folder.mkdir()
    set_last_file_dialog_directory(folder)

    get_open_file_names(
        None,
        title="Open",
        file_filter="All (*)",
        dialog_getter=lambda *args: ([], ""),
    )
    get_save_file_name(
        None,
        title="Save",
        suggested_name="sample.xyz",
        file_filter="All (*)",
        dialog_getter=lambda *args: ("", ""),
    )

    assert get_last_file_dialog_directory() == str(folder)


def test_multi_open_records_first_selected_file_parent(monkeypatch, tmp_path: Path) -> None:
    _state_path(monkeypatch, tmp_path)
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()

    get_open_file_names(
        None,
        title="Open",
        file_filter="All (*)",
        dialog_getter=lambda *args: ([str(first_dir / "a.xyz"), str(second_dir / "b.xyz")], ""),
    )

    assert get_last_file_dialog_directory() == str(first_dir)
