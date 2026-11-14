from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_file_open_feedback_only_constructs_progress_ui_for_qwidgets():
    text = (ROOT / "molecule_editor/gui/file_loading_progress.py").read_text(encoding="utf-8")
    block = text.split("def show_file_open_loading_feedback", 1)[1].split("def ensure_file_loading_cancel_button", 1)[0]
    assert "if isinstance(window, QtWidgets.QWidget):" in block
    assert "update_file_loading_progress(window, 0, total, first_path)" in block
