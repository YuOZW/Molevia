from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Optional, Sequence, Tuple


CameraCenter = Tuple[float, float, float]
CameraState = Mapping[str, object]


@dataclass(frozen=True)
class CameraTransitionPlan:
    """Camera work to perform before a scene actor update.

    ``reset_camera`` is handled inside ``VTKMoleculeView.refresh_scene()`` after
    new actors are built.  ``camera_state`` and ``view_center`` are applied
    before actor rebuilding so the first render of the new structure is already
    using the intended focal point/state.
    """

    reset_camera: bool = False
    camera_state: Optional[CameraState] = None
    view_center: Optional[CameraCenter] = None

    @property
    def applies_pre_scene_camera(self) -> bool:
        return self.camera_state is not None or self.view_center is not None


def normalize_camera_center(center: object) -> Optional[CameraCenter]:
    """Return a finite 3D center tuple, or ``None`` for invalid input."""

    if not isinstance(center, Sequence) or isinstance(center, (str, bytes)):
        return None
    if len(center) < 3:
        return None
    try:
        values = (float(center[0]), float(center[1]), float(center[2]))
    except Exception:
        return None
    if not all(value == value and value not in (float("inf"), float("-inf")) for value in values):
        return None
    return values


def build_camera_transition_plan(
    *,
    policy: str,
    reset_requested: bool = False,
    saved_camera_state: object = None,
    shared_camera_state: object = None,
    center_changed: bool = False,
    center: object = None,
) -> CameraTransitionPlan:
    """Create a pre-scene camera plan for tree/document switching.

    The previous implementation rendered the new actors first, then restored a
    saved camera or moved the view center.  That caused a visible jump.  This
    function keeps the old policy semantics while moving restorable camera work
    in front of the actor update.
    """

    normalized_policy = str(policy or "per_file")
    if normalized_policy not in {"per_file", "shared_zoom", "reset"}:
        normalized_policy = "per_file"

    saved_state = saved_camera_state if isinstance(saved_camera_state, Mapping) else None
    shared_state = shared_camera_state if isinstance(shared_camera_state, Mapping) else None
    normalized_center = normalize_camera_center(center)

    should_reset = bool(reset_requested or normalized_policy == "reset" or (normalized_policy == "per_file" and saved_state is None))
    if should_reset:
        return CameraTransitionPlan(reset_camera=True)

    camera_state: Optional[CameraState] = None
    view_center: Optional[CameraCenter] = None
    if normalized_policy == "per_file":
        camera_state = saved_state
    elif normalized_policy == "shared_zoom":
        camera_state = shared_state
        if center_changed and normalized_center is not None:
            view_center = normalized_center

    return CameraTransitionPlan(reset_camera=False, camera_state=camera_state, view_center=view_center)
