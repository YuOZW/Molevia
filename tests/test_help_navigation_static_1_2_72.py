from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CENTER=(ROOT/'molecule_editor/gui/help_center.py').read_text(encoding='utf-8')
CONTROLLER=(ROOT/'molecule_editor/gui/help_controller.py').read_text(encoding='utf-8')
MAIN=(ROOT/'molecule_editor/gui/main_window.py').read_text(encoding='utf-8')

def test_help_center_has_search_history_and_link_navigation():
    assert 'helpSearchEdit' in CENTER and 'search_help_topics' in CENTER
    assert 'def go_back' in CENTER and 'def go_forward' in CENTER
    assert 'anchorClicked.connect' in CENTER and 'QDesktopServices.openUrl' in CENTER
    assert 'scheme == "help"' in CENTER

def test_f1_routes_through_context_help_controller():
    assert 'def show_context_help' in MAIN and '.show_context_help()' in MAIN
    assert 'context_help_topic' in CONTROLLER
