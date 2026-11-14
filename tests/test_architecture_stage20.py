from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

LINE_TARGETS = {
    "molecule_editor/gui/main_window.py": 2800,
    "molecule_editor/gui/calculation_setup_dialog.py": 800,
    "molecule_editor/gui/main_window_calculation_browser.py": 750,
    "molecule_editor/gui/main_window_crystal_actions.py": 750,
    "molecule_editor/gui/structure_builder.py": 1500,
}


def test_stage20_large_gui_files_are_below_targets() -> None:
    failures: list[str] = []
    for rel, target in LINE_TARGETS.items():
        count = len((ROOT / rel).read_text(encoding="utf-8").splitlines())
        if count > target:
            failures.append(f"{rel}: {count}>{target}")
    assert not failures, "; ".join(failures)


def test_stage20_split_modules_exist() -> None:
    expected = [
        "molecule_editor/gui/builder/attachment_legacy.py",
        "molecule_editor/gui/calculation_setup/input_model.py",
        "molecule_editor/gui/calculation_browser/tool_area.py",
        "molecule_editor/gui/crystal/metadata_dialogs.py",
    ]
    for rel in expected:
        assert (ROOT / rel).exists(), rel


def test_stage20_development_notes_document_cleanup() -> None:
    text = (ROOT / "docs/developer/development.md").read_text(encoding="utf-8")
    assert "current" in text.lower()
    assert "line-count guardrails" in text
    assert "main_window_file_actions.py" in text
    assert "gui/action_registry.py" in text
    assert "Historical Stage/Priority implementation notes" in text


def test_stage20_crystal_metadata_mixin_is_connected_to_actions() -> None:
    from molecule_editor.gui.main_window_crystal_actions import CrystalActionsMixin

    assert hasattr(CrystalActionsMixin, "show_crystal_read_warnings")
    assert hasattr(CrystalActionsMixin, "show_crystal_metadata_dialog")


def test_stage20_main_window_exposes_crystal_warning_handlers_directly() -> None:
    from molecule_editor.gui.main_window import MainWindow

    assert hasattr(MainWindow, "show_crystal_read_warnings")
    assert hasattr(MainWindow, "show_crystal_metadata_dialog")


def test_stage20_main_window_action_handlers_exist() -> None:
    import re
    from molecule_editor.gui.main_window import MainWindow

    text = (ROOT / "molecule_editor/gui/main_window.py").read_text(encoding="utf-8")
    handlers = sorted(set(re.findall(r"\.triggered\.connect\(self\.([A-Za-z_][A-Za-z0-9_]*)\)", text)))
    missing = [name for name in handlers if not hasattr(MainWindow, name)]
    assert not missing, ", ".join(missing)


def test_stage20_split_gui_modules_import_cleanly() -> None:
    import importlib

    modules = [
        "molecule_editor.gui.calculation_browser.tool_area",
        "molecule_editor.gui.calculation_setup.input_model",
        "molecule_editor.gui.crystal.metadata_dialogs",
        "molecule_editor.gui.builder.attachment_legacy",
    ]
    for module_name in modules:
        importlib.import_module(module_name)


def test_stage20_tool_area_imports_qtcore_for_user_role_access() -> None:
    text = (ROOT / "molecule_editor/gui/calculation_browser/tool_area.py").read_text(encoding="utf-8")
    assert "QtCore.Qt.UserRole" in text
    assert "from PySide6 import QtCore" in text or "from PySide6 import QtCore," in text


def test_stage20_tool_area_imports_document_helpers() -> None:
    text = (ROOT / "molecule_editor/gui/calculation_browser/tool_area.py").read_text(encoding="utf-8")
    assert "document_kind_for_molecule" in text
    assert "document_label" in text
    assert "from molecule_editor.core.documents import DocumentKind, document_kind_for_molecule, document_label" in text


def test_stage20_preferences_dialog_applies_app_icon() -> None:
    text = (ROOT / "molecule_editor/gui/preferences/dialog.py").read_text(encoding="utf-8")
    assert "apply_app_icon(self)" in text
    assert "from molecule_editor.gui.app_icon import apply_app_icon" in text


def test_stage20_split_view_state_module_imports_cleanly() -> None:
    import importlib

    importlib.import_module("molecule_editor.gui.main_window_view_state")


def test_tree_selection_refresh_does_not_change_tabs() -> None:
    workspace_text = (ROOT / "molecule_editor" / "gui" / "workspace_manager.py").read_text(encoding="utf-8")
    assert "tabs.setCurrentIndex" not in workspace_text
    file_actions_text = (ROOT / "molecule_editor" / "gui" / "main_window_file_actions.py").read_text(encoding="utf-8")
    assert "self.tabs.setCurrentIndex(0)" in file_actions_text
