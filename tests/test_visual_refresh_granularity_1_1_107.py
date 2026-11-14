from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_visual_setters_use_dirty_refresh_dispatch() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view_visual_modes.py").read_text(encoding="utf-8")

    assert "DirtyRefreshFlags" in source
    assert 'self.request_dirty_refresh(DirtyRefreshFlags(color_dirty=True), source="set_color_mode")' in source
    assert 'self.request_dirty_refresh(DirtyRefreshFlags(style_dirty=True, color_dirty=True), source="set_style_mode")' in source
    assert 'self.request_dirty_refresh(DirtyRefreshFlags(label_dirty=True), source="set_atom_label_mode")' in source
    assert 'self.request_dirty_refresh(DirtyRefreshFlags(topology_dirty=True), source="set_display_mode")' in source
    assert 'self.request_dirty_refresh(DirtyRefreshFlags(topology_dirty=True), source="set_bond_order_display_mode")' in source


def test_dirty_refresh_mixin_has_non_topology_refresh_paths() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view_dirty_refresh.py").read_text(encoding="utf-8")

    assert "def refresh_colors" in source
    assert "def refresh_style" in source
    assert "def refresh_selection" in source
    assert "def refresh_labels_only" in source
    assert "def refresh_crystal_overlay" in source
    assert "gui.molecule_view.dirty_refresh_dispatch" in source
    assert "full_refresh_scene" in source


def test_label_refresh_can_suppress_inner_render_for_coalesced_dirty_dispatch() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view_labels_export.py").read_text(encoding="utf-8")

    assert "_suppress_dirty_label_render" in source
    assert "if (has_existing_labels or self.label_items)" in source
