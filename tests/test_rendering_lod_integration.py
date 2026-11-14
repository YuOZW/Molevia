from __future__ import annotations

from pathlib import Path


def test_molecule_view_prebuilds_hidden_low_resolution_tube_bonds_for_interaction_lod() -> None:
    view_source = Path("molecule_editor/gui/molecule_view.py").read_text(encoding="utf-8")
    lod_source = Path("molecule_editor/gui/molecule_view_lod.py").read_text(encoding="utf-8")
    lod_actor_source = Path("molecule_editor/rendering/lod_actors.py").read_text(encoding="utf-8")
    assert "interactive_bond_actors" in view_source
    assert "build_interactive_bond_lod_actor" in view_source
    assert "should_reduce_bond_tubes_during_interaction" in lod_actor_source
    assert "bond_tube_sides_override=interactive_bond_tube_sides_for_counts" in lod_actor_source
    assert "force_line_bonds=True" not in view_source
    assert "_set_interactive_bond_lod_enabled(True" in lod_source
    assert "_set_interactive_bond_lod_enabled(False" in lod_source


def test_bond_renderer_supports_tube_side_override_without_forcing_line_bonds() -> None:
    source = Path("molecule_editor/rendering/bonds.py").read_text(encoding="utf-8")
    assert "tube_sides_override: Optional[int] = None" in source
    assert "tube.SetNumberOfSides(max(3, int(tube_sides_override)))" in source
    assert "force_line_bonds" not in source


def test_styles_uses_molecule_size_for_glyph_resolution() -> None:
    source = Path("molecule_editor/rendering/styles.py").read_text(encoding="utf-8")
    assert "glyph_resolution_for_counts(len(mol.atoms), len(mol.bonds), high_quality)" in source
