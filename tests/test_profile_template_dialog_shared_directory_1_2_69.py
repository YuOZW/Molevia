from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_profile_and_template_file_dialogs_use_shared_helpers() -> None:
    targets = [
        "molecule_editor/gui/calculation_setup/execution_controller.py",
        "molecule_editor/gui/calculation_setup/templates_panel.py",
        "molecule_editor/gui/remote_profile_dialog.py",
        "molecule_editor/gui/preferences/dialog.py",
    ]
    for relative in targets:
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert "QFileDialog.getOpenFileName" not in text, relative
        assert "QFileDialog.getSaveFileName" not in text, relative
        assert "get_open_file_name(" in text, relative

    assert "get_save_file_name(" in (ROOT / "molecule_editor/gui/calculation_setup/execution_controller.py").read_text(encoding="utf-8")
    assert "get_save_file_name(" in (ROOT / "molecule_editor/gui/calculation_setup/templates_panel.py").read_text(encoding="utf-8")
    assert "get_save_file_name(" in (ROOT / "molecule_editor/gui/remote_profile_dialog.py").read_text(encoding="utf-8")


def test_executable_picker_keeps_explicit_current_path_precedence() -> None:
    text = (ROOT / "molecule_editor/gui/calculation_setup/execution_controller.py").read_text(encoding="utf-8")
    assert "preferred_path=current or None" in text
