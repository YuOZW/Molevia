from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_left_tool_area_uses_collapsible_sections() -> None:
    text = (ROOT / "molecule_editor" / "gui" / "calculation_browser" / "tool_area.py").read_text(encoding="utf-8")
    assert "def _tool_section" in text
    assert "ToolSection" in text
    assert "expanded=False" in text


def test_left_tool_area_prioritizes_common_workflows() -> None:
    text = (ROOT / "molecule_editor" / "gui" / "calculation_browser" / "tool_area.py").read_text(encoding="utf-8")
    required = [
        "結晶表示・操作",
        "計算結果",
        "分子編集・計算",
        "選択分子を全体表示",
        "統合結果ダッシュボード",
        "構造ビルダー",
    ]
    for needle in required:
        assert needle in text


def test_tool_section_widget_module_exists() -> None:
    text = (ROOT / "molecule_editor" / "gui" / "calculation_browser" / "tool_sections.py").read_text(encoding="utf-8")
    assert "class ToolSection" in text
    assert "RightArrow" in text
    assert "DownArrow" in text
