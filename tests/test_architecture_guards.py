from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ARCHITECTURE_LINE_TARGETS = {
    "molecule_editor/gui/main_window.py": 2800,
    "molecule_editor/gui/calculation_setup_dialog.py": 800,
    "molecule_editor/gui/main_window_calculation_browser.py": 750,
    "molecule_editor/gui/main_window_crystal_actions.py": 750,
    "molecule_editor/gui/structure_builder.py": 1500,
    # Priority-1 follow-up guardrails: these modules are not yet fully split,
    # but they must not silently grow during subsequent feature work.
    "molecule_editor/gui/molecule_view.py": 1600,
    "molecule_editor/core/gaussian_log.py": 1800,
    "molecule_editor/core/geometry_cleaner.py": 1120,
    "molecule_editor/crystal/packing.py": 1050,
}

EXPECTED_SPLIT_MODULES = [
    "molecule_editor/gui/main_window_input_events.py",
    "molecule_editor/gui/main_window_file_actions.py",
    "molecule_editor/gui/main_window_view_state.py",
    "molecule_editor/gui/builder/attachment_legacy.py",
    "molecule_editor/gui/calculation_setup/input_model.py",
    "molecule_editor/gui/calculation_browser/tool_area.py",
    "molecule_editor/gui/crystal/metadata_dialogs.py",
]


def test_large_files_stay_below_architecture_guardrails() -> None:
    failures: list[str] = []
    for rel, target in ARCHITECTURE_LINE_TARGETS.items():
        line_count = len((ROOT / rel).read_text(encoding="utf-8").splitlines())
        if line_count > target:
            failures.append(f"{rel}: {line_count}>{target}")
    assert not failures, "; ".join(failures)


def test_expected_gui_split_modules_exist() -> None:
    for rel in EXPECTED_SPLIT_MODULES:
        assert (ROOT / rel).exists(), rel


def test_extension_guardrail_document_exists() -> None:
    text = (ROOT / "docs" / "developer" / "architecture.md").read_text(encoding="utf-8")
    required = [
        "DocumentCapabilities",
        "edit-history snapshot conventions",
        "tests/test_architecture_guards.py",
        "gui/action_registry.py",
        "runtime Help topic identifiers",
        "docs/docs_manifest.toml",
        "architecture line targets",
    ]
    for needle in required:
        assert needle in text


def test_shared_edit_and_document_guard_modules_exist() -> None:
    from molecule_editor.core import edit_history
    from molecule_editor.core.documents import require_geometry_editable

    assert hasattr(edit_history, "GeometryEditHistory")
    assert callable(require_geometry_editable)
