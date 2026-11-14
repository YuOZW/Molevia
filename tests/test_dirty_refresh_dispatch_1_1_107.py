from __future__ import annotations

from molecule_editor.rendering.dirty_refresh import (
    DirtyRefreshFlags,
    combine_dirty_flags,
    dirty_flags_for_visual_setting,
    dirty_refresh_action_names,
)


def test_dirty_refresh_visual_setting_routes_are_granular() -> None:
    assert dirty_flags_for_visual_setting("visual.atom_label_mode") == DirtyRefreshFlags(label_dirty=True)
    assert dirty_flags_for_visual_setting("visual.color_mode") == DirtyRefreshFlags(color_dirty=True)
    assert dirty_flags_for_visual_setting("visual.style_mode") == DirtyRefreshFlags(style_dirty=True, color_dirty=True)
    assert dirty_flags_for_visual_setting("visual.display_mode") == DirtyRefreshFlags(topology_dirty=True)
    assert dirty_flags_for_visual_setting("visual.bond_order_display_mode") == DirtyRefreshFlags(topology_dirty=True)
    assert dirty_flags_for_visual_setting("visual.outline_emphasis_enabled") == DirtyRefreshFlags(topology_dirty=True)


def test_dirty_refresh_action_order_and_topology_short_circuit() -> None:
    flags = DirtyRefreshFlags(color_dirty=True, label_dirty=True, selection_dirty=True)
    assert dirty_refresh_action_names(flags) == ("colors", "labels", "selection")

    topology = flags.merge(DirtyRefreshFlags(topology_dirty=True))
    assert dirty_refresh_action_names(topology) == ("full_refresh",)


def test_combine_dirty_flags_merges_without_losing_categories() -> None:
    flags = combine_dirty_flags(
        [DirtyRefreshFlags(color_dirty=True), DirtyRefreshFlags(label_dirty=True), DirtyRefreshFlags(camera_dirty=True)]
    )
    assert flags.color_dirty is True
    assert flags.label_dirty is True
    assert flags.camera_dirty is True
    assert flags.topology_dirty is False
