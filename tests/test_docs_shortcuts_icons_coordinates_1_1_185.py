from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def _read_doc(name: str) -> str:
    return (DOCS / name).read_text(encoding="utf-8")


def test_public_keyboard_shortcut_help_lists_common_controls() -> None:
    keyboard = _read_doc("user/keyboard_shortcuts.md")
    assert "Ctrl+B" in keyboard
    assert "Ctrl+A" in keyboard
    assert "Ctrl+D" in keyboard
    assert "Change bond" in keyboard or "結合を変更" in keyboard
    assert "Change bond angle" in keyboard or "結合角" in keyboard
    assert "Change dihedral" in keyboard or "二面角" in keyboard

    assert "全原子を選択 | —" in keyboard
    assert "テキストエディタ" in keyboard and "Ctrl+A" in keyboard
