from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MENUS = (ROOT / "molecule_editor/gui/main_window_menus.py").read_text(encoding="utf-8")
HELP_CENTER = (ROOT / "molecule_editor/gui/help_center.py").read_text(encoding="utf-8")
UX_EXPORTS = (ROOT / "molecule_editor/core/ux_exports.py").read_text(encoding="utf-8")
ARCH = (ROOT / "docs/developer/architecture.md").read_text(encoding="utf-8")


def test_top_level_help_menu_does_not_regress_to_internal_diagnostic_entries():
    block = MENUS.split('help_menu = self.menuBar().addMenu("ヘルプ")', 1)[1]
    for internal_action in ("settings_diagnostics_action", "display_geometry_cache_status_action", "native_status_action"):
        assert internal_action not in block
    assert "support_diagnostics_action" in block


def test_help_center_is_markdown_browser_not_plain_text_viewer():
    assert "QTextBrowser" in HELP_CENTER
    assert "setMarkdown" in HELP_CENTER
    assert "QPlainTextEdit" not in HELP_CENTER


def test_user_help_prose_is_not_reintroduced_into_python_compat_exports():
    assert 'read_help_topic("user_manual")' in UX_EXPORTS
    assert 'read_help_topic("keyboard_shortcuts")' in UX_EXPORTS
    assert "# Molevia user manual" not in UX_EXPORTS
    assert "## Mouse controls" not in UX_EXPORTS


def test_architecture_documents_help_guardrails():
    for phrase in (
        "single-source",
        "HelpController",
        "top-level Help menu",
        "Diagnostic",
        "About",
    ):
        assert phrase.casefold() in ARCH.casefold()
