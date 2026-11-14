from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL_AREA = ROOT / "molecule_editor" / "gui" / "calculation_browser" / "tool_area.py"


def _tool_area_text() -> str:
    return TOOL_AREA.read_text(encoding="utf-8")


def test_result_viewer_workflow_title_is_not_displayed() -> None:
    text = _tool_area_text()
    assert "Result viewer tools" not in text
    assert "WorkflowState.RESULT_VIEWER" in text
    assert "if not label_text:" in text


def test_common_tool_section_titles_do_not_use_frequent_label() -> None:
    text = _tool_area_text()
    forbidden = [
        "結晶: よく使う",
        "重ね合わせ: よく使う",
        "計算結果: よく使う",
    ]
    for needle in forbidden:
        assert needle not in text


def test_reachable_buttons_from_removed_common_sections_are_preserved() -> None:
    text = _tool_area_text()
    required = [
        "結晶表示・操作",
        "パッキング表示 ON/OFF",
        "選択分子を全体表示",
        "重ね合わせマネージャ",
        "差分ベクトル",
        "計算結果",
        "統合結果ダッシュボード",
        "トラジェクトリビューア",
        "分子軌道/密度解析",
    ]
    for needle in required:
        assert needle in text
