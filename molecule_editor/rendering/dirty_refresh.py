from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class DirtyRefreshFlags:
    """Fine-grained refresh request for VTK molecule views.

    The flags describe what changed in the *scene state*, not how it will be
    implemented.  Dispatch stays conservative: topology/crystal/orbital changes
    may still route to a full rebuild, while selection/label/color/style changes
    can use narrower update paths.
    """

    geometry_dirty: bool = False
    topology_dirty: bool = False
    style_dirty: bool = False
    color_dirty: bool = False
    label_dirty: bool = False
    selection_dirty: bool = False
    crystal_dirty: bool = False
    orbital_dirty: bool = False
    camera_dirty: bool = False

    def any(self) -> bool:
        return any(
            (
                self.geometry_dirty,
                self.topology_dirty,
                self.style_dirty,
                self.color_dirty,
                self.label_dirty,
                self.selection_dirty,
                self.crystal_dirty,
                self.orbital_dirty,
                self.camera_dirty,
            )
        )

    def needs_full_topology_refresh(self) -> bool:
        return bool(self.topology_dirty)

    def merge(self, *others: "DirtyRefreshFlags") -> "DirtyRefreshFlags":
        flags = [self, *others]
        return DirtyRefreshFlags(
            geometry_dirty=any(item.geometry_dirty for item in flags),
            topology_dirty=any(item.topology_dirty for item in flags),
            style_dirty=any(item.style_dirty for item in flags),
            color_dirty=any(item.color_dirty for item in flags),
            label_dirty=any(item.label_dirty for item in flags),
            selection_dirty=any(item.selection_dirty for item in flags),
            crystal_dirty=any(item.crystal_dirty for item in flags),
            orbital_dirty=any(item.orbital_dirty for item in flags),
            camera_dirty=any(item.camera_dirty for item in flags),
        )


def dirty_flags_for_visual_setting(key: str) -> DirtyRefreshFlags:
    """Return the minimal dirty category for a persisted visual setting key."""

    key = str(key or "")
    if key == "visual.atom_label_mode":
        return DirtyRefreshFlags(label_dirty=True)
    if key == "visual.color_mode":
        return DirtyRefreshFlags(color_dirty=True)
    if key == "visual.style_mode":
        # Styles affect material properties and style-transformed atom colors.
        return DirtyRefreshFlags(style_dirty=True, color_dirty=True)
    if key in {"visual.display_mode", "visual.bond_order_display_mode", "visual.outline_emphasis_enabled"}:
        # These can change generated radii, bond segmentation, tubes, or
        # silhouette pipelines, so keep them on the conservative topology path.
        return DirtyRefreshFlags(topology_dirty=True)
    return DirtyRefreshFlags()


def dirty_refresh_action_names(flags: DirtyRefreshFlags) -> tuple[str, ...]:
    """Return dispatch action names in a deterministic safe order."""

    actions: list[str] = []
    if flags.topology_dirty:
        return ("full_refresh",)
    if flags.geometry_dirty:
        actions.append("geometry")
    if flags.style_dirty:
        actions.append("style")
    elif flags.color_dirty:
        actions.append("colors")
    if flags.label_dirty:
        actions.append("labels")
    if flags.selection_dirty:
        actions.append("selection")
    if flags.crystal_dirty:
        actions.append("crystal_overlay")
    if flags.orbital_dirty:
        actions.append("orbital")
    if flags.camera_dirty:
        actions.append("camera")
    return tuple(actions)


def combine_dirty_flags(items: Iterable[DirtyRefreshFlags]) -> DirtyRefreshFlags:
    result = DirtyRefreshFlags()
    for item in items:
        result = result.merge(item)
    return result
