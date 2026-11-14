from __future__ import annotations

"""Rendering-quality presets and safe VTK application helpers."""

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class RenderingQualityPreset:
    preset_id: str
    label: str
    multisamples: int = 8
    fxaa: bool = True
    depth_peeling: bool = False
    maximum_number_of_peels: int = 8
    occlusion_ratio: float = 0.1
    shadows: bool = False
    ssao: bool = False
    export_only: bool = False

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class RenderingQualityState:
    multisamples: int | None = None
    fxaa: bool | None = None
    depth_peeling: bool | None = None
    maximum_number_of_peels: int | None = None
    occlusion_ratio: float | None = None
    shadows: bool | None = None
    ssao: bool | None = None


def builtin_rendering_quality_presets() -> dict[str, RenderingQualityPreset]:
    return {
        "interactive": RenderingQualityPreset("interactive", "Interactive", multisamples=4, fxaa=True, depth_peeling=False),
        "balanced": RenderingQualityPreset("balanced", "Balanced", multisamples=8, fxaa=True, depth_peeling=False),
        "transparent_surface": RenderingQualityPreset(
            "transparent_surface",
            "Transparent surface",
            multisamples=8,
            fxaa=True,
            depth_peeling=True,
            maximum_number_of_peels=12,
            occlusion_ratio=0.05,
        ),
        "publication_export": RenderingQualityPreset(
            "publication_export",
            "Publication export",
            multisamples=16,
            fxaa=True,
            depth_peeling=True,
            maximum_number_of_peels=24,
            occlusion_ratio=0.02,
            shadows=True,
            ssao=False,
            export_only=True,
        ),
    }


def get_rendering_quality_preset(preset_id: str) -> RenderingQualityPreset | None:
    return builtin_rendering_quality_presets().get(str(preset_id).strip().lower())


def capture_rendering_quality_state(renderer: Any, render_window: Any) -> RenderingQualityState:
    return RenderingQualityState(
        multisamples=_call_int(render_window, "GetMultiSamples"),
        fxaa=_call_bool(renderer, "GetUseFXAA"),
        depth_peeling=_call_bool(renderer, "GetUseDepthPeeling"),
        maximum_number_of_peels=_call_int(renderer, "GetMaximumNumberOfPeels"),
        occlusion_ratio=_call_float(renderer, "GetOcclusionRatio"),
        shadows=_call_bool(renderer, "GetUseShadows"),
        ssao=_call_bool(renderer, "GetUseSSAO"),
    )


def apply_rendering_quality_preset(renderer: Any, render_window: Any, preset: RenderingQualityPreset | str) -> RenderingQualityState:
    if isinstance(preset, str):
        resolved = get_rendering_quality_preset(preset)
        if resolved is None:
            raise ValueError(f"Unknown rendering quality preset: {preset}")
        preset = resolved
    old = capture_rendering_quality_state(renderer, render_window)
    _set_if_present(render_window, "SetMultiSamples", int(max(0, preset.multisamples)))
    _set_on_off(renderer, "UseFXAAOn", "UseFXAAOff", bool(preset.fxaa))
    _set_on_off(renderer, "UseDepthPeelingOn", "UseDepthPeelingOff", bool(preset.depth_peeling))
    _set_if_present(renderer, "SetMaximumNumberOfPeels", int(max(0, preset.maximum_number_of_peels)))
    _set_if_present(renderer, "SetOcclusionRatio", float(max(0.0, min(1.0, preset.occlusion_ratio))))
    _set_on_off(renderer, "UseShadowsOn", "UseShadowsOff", bool(preset.shadows))
    _set_on_off(renderer, "UseSSAOOn", "UseSSAOOff", bool(preset.ssao))
    return old


def restore_rendering_quality_state(renderer: Any, render_window: Any, state: RenderingQualityState) -> None:
    if state.multisamples is not None:
        _set_if_present(render_window, "SetMultiSamples", int(state.multisamples))
    if state.fxaa is not None:
        _set_on_off(renderer, "UseFXAAOn", "UseFXAAOff", bool(state.fxaa))
    if state.depth_peeling is not None:
        _set_on_off(renderer, "UseDepthPeelingOn", "UseDepthPeelingOff", bool(state.depth_peeling))
    if state.maximum_number_of_peels is not None:
        _set_if_present(renderer, "SetMaximumNumberOfPeels", int(state.maximum_number_of_peels))
    if state.occlusion_ratio is not None:
        _set_if_present(renderer, "SetOcclusionRatio", float(state.occlusion_ratio))
    if state.shadows is not None:
        _set_on_off(renderer, "UseShadowsOn", "UseShadowsOff", bool(state.shadows))
    if state.ssao is not None:
        _set_on_off(renderer, "UseSSAOOn", "UseSSAOOff", bool(state.ssao))


def _call_int(obj: Any, name: str) -> int | None:
    try:
        method = getattr(obj, name)
    except Exception:
        return None
    try:
        return int(method())
    except Exception:
        return None


def _call_float(obj: Any, name: str) -> float | None:
    try:
        method = getattr(obj, name)
    except Exception:
        return None
    try:
        return float(method())
    except Exception:
        return None


def _call_bool(obj: Any, name: str) -> bool | None:
    try:
        method = getattr(obj, name)
    except Exception:
        return None
    try:
        return bool(method())
    except Exception:
        return None


def _set_if_present(obj: Any, name: str, value: object) -> None:
    try:
        method = getattr(obj, name)
    except Exception:
        return
    try:
        method(value)
    except Exception:
        return


def _set_on_off(obj: Any, on_name: str, off_name: str, enabled: bool) -> None:
    name = on_name if enabled else off_name
    try:
        method = getattr(obj, name)
    except Exception:
        return
    try:
        method()
    except Exception:
        return
