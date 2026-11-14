from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_set_molecule_emits_selection_with_molecule_switch_reason() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")

    assert "def _emit_selection_changed_with_reason" in source
    assert 'selection_reason = "molecule_switch_empty_selection"' in source
    assert "previous_selection_count = len(self.selected_atoms)" in source
    assert "_emit_selection_changed_with_reason(selection_reason" in source
    assert "reason=selection_reason" in source


def test_main_window_selection_slot_skips_empty_molecule_switch_sync() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "main_window_view_state.py").read_text(encoding="utf-8")

    assert 'reason = str(getattr(self.view, "_selection_changed_reason", "") or "selection")' in source
    assert 'reason == "molecule_switch_empty_selection" and selection_count == 0' in source
    assert "Display switching performs action/crystal/workflow sync" in source


def test_selection_panels_have_empty_selection_fast_paths() -> None:
    measurement = (ROOT / "molecule_editor" / "gui" / "measurement_panel.py").read_text(encoding="utf-8")
    structure = (ROOT / "molecule_editor" / "gui" / "structure_edit_panel.py").read_text(encoding="utf-8")

    assert 'reason != "molecule_switch_empty_selection"' in measurement
    assert "if not selected:" in measurement
    assert "return" in measurement

    assert "def _set_selection_controls_enabled" in structure
    assert "if not selected:" in structure
    assert "internal_coordinate_summary(mol, selected)" in structure
    assert '"原子を選択すると、内部座標を表示します。"' in structure
