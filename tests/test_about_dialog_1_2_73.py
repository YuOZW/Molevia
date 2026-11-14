from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ABOUT=ROOT/'molecule_editor/gui/about_dialog.py'
VIEW=(ROOT/'molecule_editor/gui/main_window_view_state.py').read_text(encoding='utf-8')

def test_about_uses_dedicated_dialog_and_current_sources():
    text=ABOUT.read_text(encoding='utf-8')
    assert 'class AboutMoleviaDialog' in text
    assert 'APP_VERSION_LABEL' in text and 'system_information_text' in text and 'clipboard' in text
    assert 'release_notes' in text and 'license_and_third_party' in text
    assert '厳密GTO評価は今後' not in text
    assert 'QMessageBox.about' not in VIEW and 'AboutMoleviaDialog' in VIEW

def test_about_does_not_duplicate_feature_matrix_as_fixed_prose():
    text=ABOUT.read_text(encoding='utf-8')
    assert '50,000原子' not in text and '対応: XYZ' not in text and 'FCHK由来のMO/密度表示' not in text
