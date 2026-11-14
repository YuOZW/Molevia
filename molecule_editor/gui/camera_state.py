from __future__ import annotations

from typing import Any, Optional


def capture_camera_state(camera: Any) -> Optional[dict[str, object]]:
    if camera is None:
        return None
    try:
        return {
            "position": tuple(float(v) for v in camera.GetPosition()),
            "focal_point": tuple(float(v) for v in camera.GetFocalPoint()),
            "view_up": tuple(float(v) for v in camera.GetViewUp()),
            "parallel_scale": float(camera.GetParallelScale()),
            "view_angle": float(camera.GetViewAngle()),
            "clipping_range": tuple(float(v) for v in camera.GetClippingRange()),
            "parallel_projection": bool(camera.GetParallelProjection()),
        }
    except Exception:
        return None


def _triple(value: object) -> Optional[tuple[float, float, float]]:
    if not isinstance(value, (list, tuple)) or len(value) < 3:
        return None
    try:
        return (float(value[0]), float(value[1]), float(value[2]))
    except Exception:
        return None


def apply_camera_state(camera: Any, state: object) -> bool:
    if camera is None or not isinstance(state, dict):
        return False
    position = _triple(state.get("position"))
    focal = _triple(state.get("focal_point"))
    view_up = _triple(state.get("view_up"))
    if position is None or focal is None or view_up is None:
        return False
    try:
        camera.SetPosition(*position)
        camera.SetFocalPoint(*focal)
        camera.SetViewUp(*view_up)
        if "parallel_scale" in state:
            camera.SetParallelScale(float(state["parallel_scale"]))
        if "view_angle" in state:
            camera.SetViewAngle(float(state["view_angle"]))
        clipping = state.get("clipping_range")
        if isinstance(clipping, (list, tuple)) and len(clipping) >= 2:
            camera.SetClippingRange(float(clipping[0]), float(clipping[1]))
        if bool(state.get("parallel_projection", camera.GetParallelProjection())):
            camera.ParallelProjectionOn()
        else:
            camera.ParallelProjectionOff()
        return True
    except Exception:
        return False
