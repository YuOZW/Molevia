from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIALOG = ROOT / "molecule_editor/gui/support_diagnostics_dialog.py"
MAIN_DIAG = (ROOT / "molecule_editor/gui/main_window_diagnostics.py").read_text(encoding="utf-8")
DIAGNOSTIC_DIALOG = (ROOT / "molecule_editor/gui/diagnostic_dialog.py").read_text(encoding="utf-8")


def test_support_diagnostics_has_one_dedicated_dialog_with_grouped_sections():
    text = DIALOG.read_text(encoding="utf-8")
    assert "class SupportDiagnosticsDialog" in text
    assert "QTabWidget" in text
    for label in ("システム", "アクセラレーション", "設定", "描画キャッシュ", "ログ"):
        assert label in text
    assert "診断情報をコピー" in text
    assert "ログフォルダを開く" in text


def test_main_window_support_diagnostics_no_longer_uses_generic_text_dialog():
    block = MAIN_DIAG.split("def show_support_diagnostics", 1)[1]
    assert "SupportDiagnosticsDialog" in block
    assert "_show_text_dialog" not in block
    assert "settings_diagnostics_text" in block
    assert "display_geometry_cache_diagnostics_text" in block
    assert "diagnostics_text" in block


def test_diagnostic_dialog_routes_related_help_through_shared_help_controller_callback():
    assert "open_help_topic" in DIAGNOSTIC_DIALOG
    assert "read_help_topic" not in DIAGNOSTIC_DIALOG
    assert "HelpController" not in DIAGNOSTIC_DIALOG  # caller supplies the shared controller callback
    preview_block = DIAGNOSTIC_DIALOG.split("def open_help_preview", 1)[1]
    assert "QPlainTextEdit" not in preview_block
