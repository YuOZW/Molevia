from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_readme_no_longer_describes_calculation_setup_as_dummy() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")

    forbidden_phrases = [
        "ダミーウィンドウ",
        "ダミー項目",
        "計算実行や入力ファイル保存はまだ行いません",
    ]
    for phrase in forbidden_phrases:
        assert phrase not in text

    workflows = text.split("## Main workflows", 1)[1].split("\n## ", 1)[0]
    assert "Gaussian/xTB input generation" in workflows
    assert "input-file saving" in workflows
    assert "local execution" in workflows


def test_calculation_setup_dialog_has_no_dummy_controls() -> None:
    text = (ROOT / "molecule_editor" / "gui" / "calculation_setup_dialog.py").read_text(encoding="utf-8")

    assert "ダミー" not in text
    assert "dummy" not in text.lower()
    assert "共通メモ" in text
    assert "job_note_edit" in text


def test_constants_export_scale_default_is_defined_once() -> None:
    text = (ROOT / "molecule_editor" / "config" / "constants.py").read_text(encoding="utf-8")

    assert text.count("EXPORT_IMAGE_SCALE_DEFAULT") == 1
    assert "EXPORT_IMAGE_SCALE_MAX" in text


def test_about_dialog_does_not_repeat_obsolete_fchk_preview_limitation() -> None:
    texts = [
        (ROOT / "molecule_editor" / "gui" / "about_dialog.py").read_text(encoding="utf-8"),
        (ROOT / "molecule_editor" / "gui" / "main_window_view_state.py").read_text(encoding="utf-8"),
    ]
    text = "\n".join(texts)

    assert "FCHK由来のMO/密度表示" not in text
    assert "厳密GTO評価は今後" not in text
    assert "AboutMoleviaDialog" in text
