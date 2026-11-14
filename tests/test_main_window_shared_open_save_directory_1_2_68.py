from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_main_window_open_and_save_as_use_shared_file_dialog_helpers() -> None:
    text = (ROOT / "molecule_editor" / "gui" / "main_window_file_actions.py").read_text(encoding="utf-8")

    assert "from molecule_editor.gui.file_dialogs import get_open_file_names, get_save_file_name" in text
    assert "get_open_file_names(" in text
    assert "get_save_file_name(" in text
    assert "QtWidgets.QFileDialog.getOpenFileNames" not in text
    assert "QtWidgets.QFileDialog.getSaveFileName" not in text
    assert "_settle_input_before_native_file_dialog()" in text
    assert 'ux_input_transaction("file_dialog_open"' in text
    assert 'ux_input_transaction("file_dialog_cancel"' in text
