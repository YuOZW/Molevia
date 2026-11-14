from __future__ import annotations

from dataclasses import dataclass
import json
import shutil
from pathlib import Path

from molecule_editor.config.logging_config import get_logger
from molecule_editor.config.constants import (
    BOND_ORDER_DISPLAY_MODES,
    AUTO_BOND_ORDER_INFERENCE_MODES,
    CAMERA_PROJECTION_MODES,
    COLOR_MODES,
    CRYSTAL_PERSISTENT_PACKING_MODES,
    DEFAULT_APP_SETTINGS_PATH,
    PACKAGED_APP_SETTINGS_PATH,
    DISPLAY_MODES,
    STYLE_MODES,
    VIEW_CAMERA_POLICY_MODES,
    DEFAULT_VIEW_CAMERA_POLICY,
    DEFAULT_VTK_PREWARM_POLICY,
    VTK_PREWARM_POLICIES,
)

_LOG = get_logger(__name__)

@dataclass
class AppSettings:
    default_display_mode: str = "Ball-and-stick"
    default_color_mode: str = "Default"
    default_style_mode: str = "Default"
    default_bond_order_display_mode: str = "Explicit"
    auto_bond_order_inference: str = "conservative"
    default_camera_projection_mode: str = "Perspective"
    default_outline_emphasis_enabled: bool = False
    rotation_sensitivity: float = 4.0
    rotation_mouse_button: str = "right"
    default_visual_preset: str = "gaussview"
    builder_template_path: str = ""
    crystal_default_packing_mode: str = "asymmetric"
    high_quality_image_scale: int = 3
    view_camera_policy: str = DEFAULT_VIEW_CAMERA_POLICY
    vtk_prewarm_policy: str = DEFAULT_VTK_PREWARM_POLICY

    @classmethod
    def from_dict(cls, data: dict) -> "AppSettings":
        mode = str(data.get("default_display_mode", data.get("display_mode", "Ball-and-stick")))
        color = str(data.get("default_color_mode", data.get("color_mode", "Default")))
        style = str(data.get("default_style_mode", data.get("style_mode", "Default")))
        bond_order_display = str(data.get("default_bond_order_display_mode", data.get("bond_order_display_mode", "Explicit")))
        outline_emphasis = bool(data.get("default_outline_emphasis_enabled", data.get("outline_emphasis_enabled", False)))
        auto_bond_order = str(data.get("auto_bond_order_inference", "conservative")).strip().lower()
        camera_projection = str(data.get("default_camera_projection_mode", data.get("camera_projection_mode", "Perspective")))
        sensitivity = float(data.get("rotation_sensitivity", 4.0))
        rotation_mouse_button = str(data.get("rotation_mouse_button", "right")).strip().lower()
        if rotation_mouse_button not in {"left", "right"}:
            rotation_mouse_button = "right"
        visual_preset = str(data.get("default_visual_preset", "gaussview"))
        builder_template_path = str(data.get("builder_template_path", ""))
        crystal_default_packing_mode = str(data.get("crystal_default_packing_mode", "asymmetric"))
        high_quality_image_scale = int(data.get("high_quality_image_scale", 3))
        view_camera_policy = str(data.get("view_camera_policy", DEFAULT_VIEW_CAMERA_POLICY))
        vtk_prewarm_policy = str(data.get("vtk_prewarm_policy", DEFAULT_VTK_PREWARM_POLICY)).strip().lower()
        # Backward compatibility for the previous single style/color axis.
        if style in {"GaussView", "Modern", "Vivid", "Grayscale"}:
            color = "Monochrome" if style == "Grayscale" else "Default"
            style = "Default"
        elif style == "Flat no-shading":
            style = "Flat"
        elif style == "Metallic":
            style = "Metallic"
            if color not in COLOR_MODES:
                color = "Default"
        elif style == "Glass":
            style = "Glass"
        elif style in {"Outline3", "OutlineEmphasis"}:
            # Former outline-emphasis styles are now represented by a rendering
            # option instead of a style.
            style = "Default"
            outline_emphasis = True
        elif style in {"Test1", "OutlineEmphasis2"}:
            # Previous development builds exposed this matte illustration material
            # as 「テスト1」/「輪郭強調2」.  Keep the material as 「マット」 and
            # migrate the silhouette component to the outline toggle.
            style = "Matte"
            outline_emphasis = True
        elif style in {"Outline1", "Outline2", "Outline4"}:
            # Removed outline implementations fall back to the standard style.
            style = "Default"

        if mode not in DISPLAY_MODES:
            mode = "Ball-and-stick"
        if color not in COLOR_MODES:
            color = "Default"
        if style not in STYLE_MODES:
            style = "Default"
        if bond_order_display not in BOND_ORDER_DISPLAY_MODES:
            bond_order_display = "Explicit"
        if auto_bond_order not in AUTO_BOND_ORDER_INFERENCE_MODES:
            auto_bond_order = "conservative"
        if camera_projection not in CAMERA_PROJECTION_MODES:
            camera_projection = "Perspective"
        sensitivity = max(0.1, min(sensitivity, 10.0))
        if visual_preset not in {"gaussview", "chemcraft", "mercury", "publication"}:
            visual_preset = "gaussview"
        if crystal_default_packing_mode not in CRYSTAL_PERSISTENT_PACKING_MODES:
            crystal_default_packing_mode = "asymmetric"
        high_quality_image_scale = max(1, min(int(high_quality_image_scale), 6))
        if view_camera_policy not in VIEW_CAMERA_POLICY_MODES:
            view_camera_policy = DEFAULT_VIEW_CAMERA_POLICY
        if vtk_prewarm_policy not in VTK_PREWARM_POLICIES:
            vtk_prewarm_policy = DEFAULT_VTK_PREWARM_POLICY
        return cls(
            default_display_mode=mode,
            default_color_mode=color,
            default_style_mode=style,
            default_bond_order_display_mode=bond_order_display,
            auto_bond_order_inference=auto_bond_order,
            default_camera_projection_mode=camera_projection,
            default_outline_emphasis_enabled=outline_emphasis,
            rotation_sensitivity=sensitivity,
            rotation_mouse_button=rotation_mouse_button,
            default_visual_preset=visual_preset,
            builder_template_path=builder_template_path,
            crystal_default_packing_mode=crystal_default_packing_mode,
            high_quality_image_scale=high_quality_image_scale,
            view_camera_policy=view_camera_policy,
            vtk_prewarm_policy=vtk_prewarm_policy,
        )

    def to_dict(self) -> dict:
        return {
            "default_display_mode": self.default_display_mode,
            "default_color_mode": self.default_color_mode,
            "default_style_mode": self.default_style_mode,
            "default_bond_order_display_mode": self.default_bond_order_display_mode,
            "auto_bond_order_inference": self.auto_bond_order_inference,
            "default_camera_projection_mode": self.default_camera_projection_mode,
            "default_outline_emphasis_enabled": self.default_outline_emphasis_enabled,
            "rotation_sensitivity": self.rotation_sensitivity,
            "rotation_mouse_button": self.rotation_mouse_button,
            "default_visual_preset": self.default_visual_preset,
            "builder_template_path": self.builder_template_path,
            "crystal_default_packing_mode": self.crystal_default_packing_mode,
            "high_quality_image_scale": self.high_quality_image_scale,
            "view_camera_policy": self.view_camera_policy,
            "vtk_prewarm_policy": self.vtk_prewarm_policy,
        }


def ensure_user_settings_file() -> Path:
    path = DEFAULT_APP_SETTINGS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        packaged = PACKAGED_APP_SETTINGS_PATH
        if packaged.exists():
            shutil.copyfile(packaged, path)
        else:
            path.write_text(json.dumps(AppSettings().to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_legacy_app_settings() -> AppSettings:
    """Read only the pre-1.2.75 flat settings file for migration compatibility."""
    try:
        path = ensure_user_settings_file()
        data = json.loads(path.read_text(encoding="utf-8"))
        return AppSettings.from_dict(data) if isinstance(data, dict) else AppSettings()
    except Exception:
        _LOG.exception("Failed to load legacy application settings; using defaults")
        return AppSettings()


def write_legacy_app_settings_mirror(settings: AppSettings) -> None:
    path = ensure_user_settings_file()
    path.write_text(json.dumps(settings.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_app_settings() -> AppSettings:
    """Deprecated compatibility view backed by canonical Preferences."""
    try:
        from molecule_editor.config.preferences_store import app_settings_from_preferences, load_startup_preferences
        return app_settings_from_preferences(load_startup_preferences())
    except Exception:
        _LOG.exception("Failed to load canonical preferences compatibility view; using defaults")
        return AppSettings()


def save_app_settings(settings: AppSettings) -> None:
    """Deprecated compatibility write that migrates through canonical Preferences."""
    from molecule_editor.config.preferences_store import (
        load_canonical_preferences, preferences_from_app_settings, save_preferences_with_legacy_mirror,
    )
    current = load_canonical_preferences(legacy_settings=settings)
    save_preferences_with_legacy_mirror(preferences_from_app_settings(settings, base=current))
