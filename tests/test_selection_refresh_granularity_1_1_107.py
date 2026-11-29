from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_selection_methods_route_through_selection_only_refresh() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")
    source += (ROOT / "molecule_editor" / "gui" / "molecule_view_figure.py").read_text(encoding="utf-8")

    assert 'self.refresh_selection(render=True, emit=emit, source="set_selected_atoms")' in source
    assert 'self.refresh_selection(render=True, emit=True, source="clear_selection")' in source
    assert 'self.refresh_selection(render=True, emit=True, source="select_all_atoms")' in source
    assert 'self.refresh_selection(render=True, emit=True, source="invert_selection")' in source
    assert 'self.refresh_selection(render=True, emit=True, source="pick_position")' in source


def test_crystal_overlay_setters_use_crystal_dirty_path_for_overlay_only_changes() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view_crystal_overlays.py").read_text(encoding="utf-8")

    assert "DirtyRefreshFlags(crystal_dirty=True)" in source
    assert 'source="set_crystal_interaction_layer"' in source
    assert 'source="set_crystal_miller_plane"' in source
    assert 'source="set_crystal_void_visible"' in source
    assert 'source="set_crystal_polyhedra_enabled"' in source
