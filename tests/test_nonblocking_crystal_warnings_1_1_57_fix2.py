from __future__ import annotations

from pathlib import Path


CRYSTAL_WARNING_FILES = [
    Path("molecule_editor/gui/main_window_crystal_settings.py"),
    Path("molecule_editor/gui/main_window_crystal_actions.py"),
    Path("molecule_editor/gui/crystal/packing_dialogs.py"),
]


def test_crystal_display_error_paths_use_nonblocking_warning_helper() -> None:
    for path in CRYSTAL_WARNING_FILES:
        source = path.read_text(encoding="utf-8")
        assert "safe_warning" in source
        assert "QMessageBox.warning" not in source


def test_message_box_helper_documents_offscreen_pytest_suppression() -> None:
    source = Path("molecule_editor/gui/message_boxes.py").read_text(encoding="utf-8")
    assert "PYTEST_CURRENT_TEST" in source
    assert "QT_QPA_PLATFORM" in source
    assert "MOLEVIA_SUPPRESS_MODAL_DIALOGS" in source
