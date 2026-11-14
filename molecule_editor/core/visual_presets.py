from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Any, Optional


@dataclass(frozen=True)
class CameraState:
    position: tuple[float, float, float]
    focal_point: tuple[float, float, float]
    view_up: tuple[float, float, float]
    parallel_scale: float
    clipping_range: tuple[float, float]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CameraState":
        return cls(
            position=tuple(float(x) for x in data.get("position", (0.0, 0.0, 1.0)))[:3],
            focal_point=tuple(float(x) for x in data.get("focal_point", (0.0, 0.0, 0.0)))[:3],
            view_up=tuple(float(x) for x in data.get("view_up", (0.0, 1.0, 0.0)))[:3],
            parallel_scale=float(data.get("parallel_scale", 1.0)),
            clipping_range=tuple(float(x) for x in data.get("clipping_range", (0.1, 1000.0)))[:2],
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VisualPreset:
    preset_id: str
    label: str
    display_mode: str = "Ball-and-stick"
    color_mode: str = "Default"
    style_mode: str = "Default"
    bond_order_display_mode: str = "Explicit"
    atom_label_mode: str = "none"
    outline_emphasis: bool = False
    axes_visible: bool = True
    background_rgb: tuple[float, float, float] = (1.0, 1.0, 1.0)
    camera: Optional[CameraState] = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["camera"] = self.camera.to_dict() if self.camera is not None else None
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VisualPreset":
        camera_data = data.get("camera")
        camera = CameraState.from_dict(camera_data) if isinstance(camera_data, dict) else None
        return cls(
            preset_id=str(data.get("preset_id", "custom")),
            label=str(data.get("label", data.get("preset_id", "Custom"))),
            display_mode=str(data.get("display_mode", "Ball-and-stick")),
            color_mode=str(data.get("color_mode", "Default")),
            style_mode=str(data.get("style_mode", "Default")),
            bond_order_display_mode=str(data.get("bond_order_display_mode", "Explicit")),
            atom_label_mode=str(data.get("atom_label_mode", "none")),
            outline_emphasis=bool(data.get("outline_emphasis", False)),
            axes_visible=bool(data.get("axes_visible", True)),
            background_rgb=tuple(float(x) for x in data.get("background_rgb", (1.0, 1.0, 1.0)))[:3],
            camera=camera,
        )


def builtin_visual_presets() -> dict[str, VisualPreset]:
    return {
        "gaussview": VisualPreset("gaussview", "GaussView風", "Ball-and-stick", "Default", "Default", "Explicit", "none", False, True),
        "chemcraft": VisualPreset("chemcraft", "Chemcraft風", "Ball-and-stick", "Default", "Plastic", "Explicit", "none", False, True),
        "mercury": VisualPreset("mercury", "Mercury風", "Ball-and-stick", "Default", "Matte", "Explicit", "element", False, True),
        "publication": VisualPreset("publication", "論文図風", "Ball-and-stick", "Default", "Matte", "Explicit", "none", True, False),
    }


def get_visual_preset(preset_id: str) -> Optional[VisualPreset]:
    return builtin_visual_presets().get(str(preset_id).strip().lower())


def visual_preferences_for_preset(preferences: Any, preset_id: str):
    """Return ``preferences`` with only preset-owned visual fields replaced.

    Camera policy, projection, interaction sensitivity, and other persistent
    fields remain untouched.  This keeps the Preferences preset selector and
    the actual startup/runtime visual fields consistent without erasing
    unrelated settings.
    """

    preset = get_visual_preset(preset_id)
    if preset is None:
        return preferences
    return replace(
        preferences,
        visual_preset=preset.preset_id,
        display_mode=preset.display_mode,
        color_mode=preset.color_mode,
        style_mode=preset.style_mode,
        bond_order_display_mode=preset.bond_order_display_mode,
        atom_label_mode=preset.atom_label_mode,
        outline_emphasis_enabled=preset.outline_emphasis,
    )


def capture_camera_state(camera: Any) -> CameraState:
    return CameraState(
        position=tuple(float(x) for x in camera.GetPosition()),
        focal_point=tuple(float(x) for x in camera.GetFocalPoint()),
        view_up=tuple(float(x) for x in camera.GetViewUp()),
        parallel_scale=float(camera.GetParallelScale()),
        clipping_range=tuple(float(x) for x in camera.GetClippingRange()),
    )


def apply_camera_state(camera: Any, state: CameraState) -> None:
    camera.SetPosition(*state.position)
    camera.SetFocalPoint(*state.focal_point)
    camera.SetViewUp(*state.view_up)
    camera.SetParallelScale(float(state.parallel_scale))
    camera.SetClippingRange(*state.clipping_range)
