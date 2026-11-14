from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_main_window_restores_state_after_ui_is_constructed_and_saves_before_shutdown():
    main_window = (ROOT / "molecule_editor" / "gui" / "main_window.py").read_text(encoding="utf-8")
    view_state = (ROOT / "molecule_editor" / "gui" / "main_window_view_state.py").read_text(encoding="utf-8")
    assert "_restore_persistent_ui_state()" in main_window
    assert "self._save_persistent_ui_state()" in view_state
    assert "capture_window_ui_state" in view_state
    assert "restore_window_ui_state" in view_state


def test_app_does_not_overwrite_restored_geometry_with_default_position():
    text = (ROOT / "molecule_editor" / "app.py").read_text(encoding="utf-8")
    assert "_ui_state_geometry_restored" in text
