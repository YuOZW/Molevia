from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_preferences_dialog_has_search_and_reset_contract():
    text = (ROOT / "molecule_editor/gui/preferences/dialog.py").read_text(encoding="utf-8")
    assert "設定を検索" in text
    assert "_filter_pages" in text
    assert "すべて初期値に戻す" in text
    assert "UI履歴は変更しません" in text
    assert "self._applied = defaults" in text


def test_each_preferences_page_keeps_page_reset_entry():
    text = (ROOT / "molecule_editor/gui/preferences/page_base.py").read_text(encoding="utf-8")
    assert "このページを既定値に戻す" in text
