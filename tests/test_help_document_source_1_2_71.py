from pathlib import Path
from molecule_editor.core.ux_exports import shortcuts_text, user_manual_text
ROOT=Path(__file__).resolve().parents[1]

def test_compatibility_help_exports_read_canonical_markdown():
    assert user_manual_text()==(ROOT/'docs/user/user_manual.md').read_text(encoding='utf-8')
    assert shortcuts_text()==(ROOT/'docs/user/keyboard_shortcuts.md').read_text(encoding='utf-8')

def test_help_center_and_controller_are_dedicated_modules():
    center=(ROOT/'molecule_editor/gui/help_center.py').read_text(encoding='utf-8')
    controller=(ROOT/'molecule_editor/gui/help_controller.py').read_text(encoding='utf-8')
    assert 'QTextBrowser' in center and 'setMarkdown' in center
    assert 'setModal(False)' in center
    assert 'def _ensure_dialog' in controller
