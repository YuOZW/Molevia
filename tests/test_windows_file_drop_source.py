from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_windows_shell_drop_fallback_is_registered_from_input_events() -> None:
    input_events = (ROOT / "molecule_editor/gui/main_window_input_events.py").read_text(encoding="utf-8")
    windows_drop = (ROOT / "molecule_editor/gui/windows_file_drop.py").read_text(encoding="utf-8")
    assert "enable_windows_shell_file_drop(widget)" in input_events
    assert "def nativeEvent" in input_events
    assert "paths_from_native_drop_message" in input_events
    assert "WM_DROPFILES" in windows_drop
    assert "DragAcceptFiles" in windows_drop
    assert "DragQueryFileW" in windows_drop
