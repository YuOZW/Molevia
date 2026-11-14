from __future__ import annotations

from pathlib import Path

from molecule_editor.config.ui_state import get_last_file_dialog_directory, set_last_file_dialog_directory
from molecule_editor.gui.file_dialogs import get_open_file_name, get_save_file_name

ROOT = Path(__file__).resolve().parents[1]


def _state_path(monkeypatch, tmp_path: Path) -> Path:
    path = tmp_path / "ui_state.json"
    monkeypatch.setenv("MOLEVIA_UI_STATE_PATH", str(path))
    return path


def test_preferred_open_path_wins_over_shared_history_then_selection_updates_history(monkeypatch, tmp_path: Path) -> None:
    _state_path(monkeypatch, tmp_path)
    shared = tmp_path / "shared"
    preferred = tmp_path / "preferred"
    selected = tmp_path / "selected"
    shared.mkdir(); preferred.mkdir(); selected.mkdir()
    set_last_file_dialog_directory(shared)
    seen: list[str] = []

    path, _ = get_open_file_name(
        None,
        title="Open",
        file_filter="All (*)",
        preferred_path=preferred / "program.exe",
        dialog_getter=lambda _p, _t, initial, filt: (seen.append(initial) or str(selected / "chosen.exe"), filt),
    )

    assert path == str(selected / "chosen.exe")
    assert seen == [str(preferred)]
    assert get_last_file_dialog_directory() == str(selected)


def test_preferred_save_path_wins_over_shared_history_but_cancel_preserves_history(monkeypatch, tmp_path: Path) -> None:
    _state_path(monkeypatch, tmp_path)
    shared = tmp_path / "shared"
    preferred = tmp_path / "preferred"
    shared.mkdir(); preferred.mkdir()
    set_last_file_dialog_directory(shared)
    seen: list[str] = []

    path, _ = get_save_file_name(
        None,
        title="Save",
        suggested_name="profile.json",
        file_filter="JSON (*.json)",
        preferred_path=preferred,
        dialog_getter=lambda _p, _t, initial, filt: (seen.append(initial) or "", filt),
    )

    assert path == ""
    assert seen == [str(preferred / "profile.json")]
    assert get_last_file_dialog_directory() == str(shared)


def test_only_shared_file_dialog_wrapper_keeps_direct_standard_qfiledialog_calls() -> None:
    gui_root = ROOT / "molecule_editor" / "gui"
    offenders: list[str] = []
    for path in gui_root.rglob("*.py"):
        if path.name == "file_dialogs.py":
            continue
        text = path.read_text(encoding="utf-8")
        for needle in (
            "QFileDialog.getOpenFileName",
            "QFileDialog.getOpenFileNames",
            "QFileDialog.getSaveFileName",
        ):
            if needle in text:
                offenders.append(f"{path.relative_to(ROOT)}: {needle}")
    assert offenders == []


def test_directory_pickers_remain_direct_and_separate_from_shared_file_history() -> None:
    expected = {
        "molecule_editor/gui/calculation_setup/execution_controller.py",
        "molecule_editor/gui/job_dashboard.py",
        "molecule_editor/gui/main_window_export_actions.py",
        "molecule_editor/gui/result_dashboard.py",
        "molecule_editor/gui/trajectory_viewer.py",
    }
    actual: set[str] = set()
    for path in (ROOT / "molecule_editor" / "gui").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "QFileDialog.getExistingDirectory" in text:
            actual.add(path.relative_to(ROOT).as_posix())
    assert actual == expected
