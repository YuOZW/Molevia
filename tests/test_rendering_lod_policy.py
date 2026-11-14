from __future__ import annotations

from molecule_editor.config import constants as c
from molecule_editor.rendering.lod import (
    glyph_resolution_for_counts,
    interactive_bond_tube_sides_for_counts,
    lod_level_for_counts,
    rendering_lod_policy,
    should_reduce_bond_tubes_during_interaction,
)


def test_interactive_atom_resolution_decreases_for_large_structures() -> None:
    assert glyph_resolution_for_counts(20, 19, high_quality=False) == (
        c.INTERACTIVE_GLYPH_THETA_RESOLUTION,
        c.INTERACTIVE_GLYPH_PHI_RESOLUTION,
    )
    assert glyph_resolution_for_counts(c.INTERACTIVE_LOD_LARGE_ATOM_THRESHOLD, 0, high_quality=False) == (
        c.INTERACTIVE_LARGE_GLYPH_THETA_RESOLUTION,
        c.INTERACTIVE_LARGE_GLYPH_PHI_RESOLUTION,
    )
    assert glyph_resolution_for_counts(c.INTERACTIVE_LOD_HUGE_ATOM_THRESHOLD, 0, high_quality=False) == (
        c.INTERACTIVE_HUGE_GLYPH_THETA_RESOLUTION,
        c.INTERACTIVE_HUGE_GLYPH_PHI_RESOLUTION,
    )


def test_static_atom_resolution_stays_high_quality() -> None:
    assert glyph_resolution_for_counts(50_000, 50_000, high_quality=True) == (
        c.STATIC_GLYPH_THETA_RESOLUTION,
        c.STATIC_GLYPH_PHI_RESOLUTION,
    )


def test_lod_level_uses_atom_or_bond_count() -> None:
    assert lod_level_for_counts(10, 10) == "normal"
    assert lod_level_for_counts(10, c.INTERACTIVE_LOD_LARGE_BOND_THRESHOLD) == "large"
    assert lod_level_for_counts(c.INTERACTIVE_LOD_HUGE_ATOM_THRESHOLD, 10) == "huge"


def test_interactive_bond_tube_resolution_reduces_only_for_large_ball_and_stick_structures() -> None:
    assert not should_reduce_bond_tubes_during_interaction(100, 100, "Ball-and-stick")
    assert should_reduce_bond_tubes_during_interaction(
        c.INTERACTIVE_BOND_TUBE_LOD_ATOM_THRESHOLD, 100, "Ball-and-stick"
    )
    assert should_reduce_bond_tubes_during_interaction(
        100, c.INTERACTIVE_BOND_TUBE_LOD_COUNT_THRESHOLD, "Ball-and-stick"
    )
    assert not should_reduce_bond_tubes_during_interaction(
        c.INTERACTIVE_BOND_TUBE_LOD_ATOM_THRESHOLD, c.INTERACTIVE_BOND_TUBE_LOD_COUNT_THRESHOLD, "Line"
    )


def test_interactive_bond_tube_sides_follow_lod_level() -> None:
    assert interactive_bond_tube_sides_for_counts(100, 100) is None
    assert interactive_bond_tube_sides_for_counts(c.INTERACTIVE_LOD_LARGE_ATOM_THRESHOLD, 0) == (
        c.INTERACTIVE_LARGE_BOND_TUBE_SIDES
    )
    assert interactive_bond_tube_sides_for_counts(c.INTERACTIVE_LOD_HUGE_ATOM_THRESHOLD, 0) == (
        c.INTERACTIVE_HUGE_BOND_TUBE_SIDES
    )


def test_rendering_lod_policy_summarizes_interactive_choices() -> None:
    policy = rendering_lod_policy(c.INTERACTIVE_LOD_HUGE_ATOM_THRESHOLD, 0, "Ball-and-stick")
    assert policy.level == "huge"
    assert policy.interactive_atom_theta_resolution == c.INTERACTIVE_HUGE_GLYPH_THETA_RESOLUTION
    assert policy.interactive_atom_phi_resolution == c.INTERACTIVE_HUGE_GLYPH_PHI_RESOLUTION
    assert policy.reduce_bond_tube_resolution_during_interaction is True
    assert policy.interactive_bond_tube_sides == c.INTERACTIVE_HUGE_BOND_TUBE_SIDES
