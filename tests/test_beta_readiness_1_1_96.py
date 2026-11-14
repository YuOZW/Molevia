from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_beta_readiness_docs_and_help_topics_exist() -> None:
    from molecule_editor.core.beta_readiness import beta_readiness_report, required_beta_docs
    from molecule_editor.core.help_topics import builtin_help_topics, help_topic_path

    report = beta_readiness_report(ROOT)
    assert report.ready
    required = {item.relative_path for item in required_beta_docs()}
    assert "docs/user/quick_start.md" in required
    assert "docs/user/workflow_help.md" in required
    assert "docs/user/keyboard_shortcuts.md" in required
    assert "docs/developer/release/release_checklist.md" in required
    assert "docs/user/known_limitations.md" in required
    for item in report.docs:
        assert item.exists, item.relative_path
    topics = builtin_help_topics()
    for topic_id in ["quick_start", "workflow_help", "keyboard_shortcuts", "beta_known_limitations"]:
        assert topic_id in topics
        assert help_topic_path(topic_id, root=ROOT / "docs").is_file()


def test_shortcut_registry_has_no_default_conflicts_and_docs_cover_shortcuts() -> None:
    from molecule_editor.core.beta_readiness import beta_readiness_report
    from molecule_editor.core.shortcut_registry import default_shortcuts, find_shortcut_conflicts

    assert not find_shortcut_conflicts()
    report = beta_readiness_report(ROOT)
    assert not report.shortcut_conflicts
    shortcut_doc = (ROOT / "docs" / "user" / "keyboard_shortcuts.md").read_text(encoding="utf-8")
    for definition in default_shortcuts().values():
        if definition.default_sequence:
            assert definition.default_sequence in shortcut_doc


def test_settings_migration_final_check_accepts_legacy_metadata() -> None:
    from molecule_editor.core.beta_readiness import settings_migration_final_check
    from molecule_editor.core.models import Atom, Molecule

    mol = Molecule(
        "legacy",
        "",
        atoms=[Atom("O", 0.0, 0.0, 0.0)],
        bonds=[],
        metadata={
            "crystal_display_mode": "unit_cell",
            "crystal_ellipsoid_style": "mesh",
            "crystal_void_probe_radius": "1.4",
            "settings_scope": {"crystal": "runtime"},
        },
    )
    result = settings_migration_final_check(mol)
    assert result.ok
    assert result.effective_values["crystal.display_mode"] == "unit_cell"
    assert result.effective_values["crystal_overlay.ellipsoid_style"] == "wireframe"


def test_release_checklist_and_sample_project_are_beta_ready() -> None:
    from molecule_editor.core.beta_readiness import beta_readiness_report, release_checklist_items, sample_project_manifest

    checklist = release_checklist_items()
    ids = {item.item_id for item in checklist}
    assert {"tests", "docs", "release_zip", "known_limitations", "settings_migration"}.issubset(ids)
    report = beta_readiness_report(ROOT)
    assert report.checklist_complete
    sample = sample_project_manifest(ROOT)
    assert sample["stage"] >= 20
    assert {"remote_gaussian", "xtb", "psi4", "lammps", "crystal"}.issubset(set(sample["workflows"]))


def test_help_menu_actions_include_beta_readiness_topics() -> None:
    import pytest

    pytest.importorskip("PySide6")
    from molecule_editor.gui.main_window import MainWindow
    from tests.qt_test_utils import make_qt_app

    qt = make_qt_app(require_vtk=False, disable_vtk_render=True)
    window = MainWindow()
    try:
        assert hasattr(window, "help_workflow_help_action")
        assert hasattr(window, "help_shortcuts_reference_action")
        assert hasattr(window, "help_beta_limitations_action")
        assert window.help_workflow_help_action.text()
        assert window.help_beta_limitations_action.text()
    finally:
        window.close()
        qt.app.processEvents()
