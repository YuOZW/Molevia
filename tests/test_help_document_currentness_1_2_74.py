from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs/user"


def test_workflow_help_no_longer_mentions_removed_bottom_panel():
    text = (DOCS / "workflow_help.md").read_text(encoding="utf-8").casefold()
    assert "bottom-panel" not in text
    assert "bottom panel" not in text


def test_keyboard_shortcuts_has_no_historical_alpha_release_notes():
    text = (DOCS / "keyboard_shortcuts.md").read_text(encoding="utf-8")
    assert "Notes for alpha" not in text
    assert "alpha 1.1.185" not in text
    assert "F1" in text and "現在のワークフロー" in text


def test_user_manual_points_to_integrated_support_diagnostics():
    text = (DOCS / "user_manual.md").read_text(encoding="utf-8")
    assert "ヘルプ > 診断情報..." in text
    assert "Help > Settings diagnostics" not in text
    assert "DisplayGeometry cache status" not in text
    assert "C++ acceleration status" not in text


def test_current_help_does_not_describe_exact_gto_as_future_work():
    corpus = "\n".join(path.read_text(encoding="utf-8") for path in DOCS.rglob("*.md"))
    stale_phrases = ("厳密GTO評価は今後", "exact GTO evaluation is future", "lightweight preview only")
    for phrase in stale_phrases:
        assert phrase.casefold() not in corpus.casefold()
