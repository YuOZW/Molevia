from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
MENUS=(ROOT/'molecule_editor/gui/main_window_menus.py').read_text(encoding='utf-8')
ACTIONS=(ROOT/'molecule_editor/gui/main_window_actions.py').read_text(encoding='utf-8')

def _help_block(): return MENUS.split('help_menu = self.menuBar().addMenu("ヘルプ")',1)[1]

def test_help_menu_uses_normalized_user_facing_entries():
    block=_help_block()
    assert 'addMenu("チュートリアル")' in block
    assert 'help_troubleshooting_action' in block and 'help_beta_limitations_action' in block
    assert 'support_diagnostics_action' in block and 'about_action' in block
    assert 'settings_diagnostics_action' not in block
    assert 'display_geometry_cache_status_action' not in block
    assert 'native_status_action' not in block
    assert 'load_element_config_action' not in block

def test_preferences_is_in_edit_menu_and_uses_qt_preferences_role():
    edit=MENUS.split('edit_menu = self.menuBar().addMenu("編集")',1)[1].split('view_menu = self.menuBar().addMenu("表示")',1)[0]
    assert 'load_element_config_action' in edit
    assert 'PreferencesRole' in ACTIONS

def test_about_uses_qt_about_role_and_help_has_f1():
    assert 'AboutRole' in ACTIONS
    assert 'QtGui.QKeySequence("F1")' in ACTIONS
