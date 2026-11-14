from __future__ import annotations

from molecule_editor.config import constants as c
from molecule_editor.rendering.large_scene_lod import large_scene_lod_policy_for_counts


def test_large_scene_policy_keeps_line_display_as_line_segments() -> None:
    policy = large_scene_lod_policy_for_counts(
        atom_count=6_500,
        bond_count=6_499,
        crystal_display_mode="packing_1x1x1",
        display_mode="Line",
        bond_order_display_mode="Explicit",
        outline_emphasis_enabled=True,
    )

    assert policy.enabled is True
    assert policy.bond_tube_sides_override is None
    assert policy.bond_order_display_mode == "Single"
    assert policy.outline_emphasis_enabled is False


def test_large_scene_policy_does_not_disable_existing_single_bond_mode() -> None:
    policy = large_scene_lod_policy_for_counts(
        atom_count=c.LARGE_SCENE_LOD_ATOM_THRESHOLD,
        bond_count=1,
        crystal_display_mode="unit_cell",
        display_mode="Ball-and-stick",
        bond_order_display_mode="Single",
        outline_emphasis_enabled=False,
    )

    assert policy.enabled is True
    assert policy.bond_order_display_mode == "Single"
    assert policy.outline_emphasis_enabled is False
    assert policy.build_interactive_bond_actor is False


def test_small_unit_cell_keeps_full_quality_path() -> None:
    policy = large_scene_lod_policy_for_counts(
        atom_count=200,
        bond_count=210,
        crystal_display_mode="unit_cell",
        display_mode="Ball-and-stick",
        bond_order_display_mode="Explicit",
        outline_emphasis_enabled=True,
    )

    assert policy.enabled is False
    assert policy.atom_high_quality is True
    assert policy.bond_order_display_mode == "Explicit"
    assert policy.outline_emphasis_enabled is True
