from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_interaction_lod_restores_static_quality_with_one_coalesced_render() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view_lod.py").read_text(encoding="utf-8")

    assert '_render(source="interactive_atom_quality")' in source
    assert '_render(source="static_atom_quality")' in source
    assert 'self._set_atom_glyph_resolution(high_quality=True, render=False)' in source
    assert 'self._set_outline_actors_visible(True, render=False)' in source
    assert 'self._set_outline_actors_visible(True, render=True)' not in source


def test_molecule_view_keeps_render_guardrail_after_mixin_split() -> None:
    view_source = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")
    render_source = (ROOT / "molecule_editor" / "gui" / "molecule_view_rendering.py").read_text(encoding="utf-8")

    assert len(view_source.splitlines()) <= 1600
    assert "class RenderRequestCoalescingMixin" in render_source
    assert "gui.molecule_view.render_flushed" in render_source
