from __future__ import annotations

from pathlib import Path


def test_live_edit_dialog_uses_coalesced_preview_and_single_undo_push() -> None:
    source = Path("molecule_editor/gui/main_window.py").read_text(encoding="utf-8")

    assert "gui.live_edit.preview_queued" in source
    assert "gui.live_edit.preview_apply" in source
    assert "preview_timer.setInterval(16)" in source
    assert "flush_live_preview_before_accept" in source
    assert "self._push_specific_undo_snapshot(mol, original)\n                self._push_specific_undo_snapshot(mol, original)" not in source
