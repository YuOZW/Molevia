from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Sequence, Tuple

from molecule_editor.config.constants import DEFAULT_ELEMENT_CONFIG_PATH
from molecule_editor.config.logging_config import get_logger

_LOG = get_logger(__name__)
from molecule_editor.utils.geometry import clamp

COLOR_MODE_TO_COLOR_KEY = {
    "Default": "default",
    "Monochrome": "monochrome",
}

_LEGACY_STYLE_TO_COLOR_KEY = {
    "GaussView": "default",
    "Pastel": "default",
    "Flat no-shading": "default",
    "Vivid": "default",
    "Grayscale": "monochrome",
    "Metallic": "monochrome",
    "Glass": "default",
}

FALLBACK_ELEMENT_CONFIG = {
    "defaults": {
        "covalent_radius": 0.77,
        "vdw_radius": 1.70,
        "ball_and_stick_radius": 0.32,
        "line_radius": 0.055,
        "colors": {
            "default": [140, 140, 140],
            "monochrome": [155, 155, 155],
            "cpk": [140, 140, 140],
            "pastel": [190, 195, 200],
        },
    },
    "elements": {},
}


class ElementStyleConfig:
    """External element style/radius configuration loaded from JSON."""

    def __init__(self, data: dict, path: Optional[Path] = None) -> None:
        self.data = data
        self.path = path
        self.defaults = data.get("defaults", {})
        self.elements = data.get("elements", {})

    @classmethod
    def from_file(cls, path: str | Path) -> "ElementStyleConfig":
        config_path = Path(path)
        with config_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "elements" not in data:
            raise ValueError("Element config must be a JSON object with an 'elements' object")
        if not isinstance(data.get("elements"), dict):
            raise ValueError("Element config field 'elements' must be an object")
        return cls(data=data, path=config_path)

    @classmethod
    def fallback(cls) -> "ElementStyleConfig":
        return cls(data=FALLBACK_ELEMENT_CONFIG, path=None)

    def element(self, symbol: str) -> dict:
        return self.elements.get(symbol, {})

    def covalent_radius(self, symbol: str) -> float:
        return float(self.element(symbol).get("covalent_radius", self.defaults.get("covalent_radius", 0.77)))

    def vdw_radius(self, symbol: str) -> float:
        return float(self.element(symbol).get("vdw_radius", self.defaults.get("vdw_radius", 1.70)))

    def ball_and_stick_radius(self, symbol: str) -> float:
        element = self.element(symbol)
        return float(element.get("ball_and_stick_radius", self.defaults.get("ball_and_stick_radius", 0.32)))

    def line_radius(self, symbol: str) -> float:
        element = self.element(symbol)
        return float(element.get("line_radius", self.defaults.get("line_radius", 0.055)))

    def color(self, symbol: str, color_mode: str = "Default", style: str = "Default") -> Tuple[float, float, float]:
        """Return element color for the selected color mode.

        `style` is accepted for backward compatibility but material style is
        handled by the rendering layer.  Legacy style names are mapped to the
        closest new color mode when old code/config is encountered.
        """
        color_key = COLOR_MODE_TO_COLOR_KEY.get(color_mode)
        if color_key is None:
            color_key = _LEGACY_STYLE_TO_COLOR_KEY.get(color_mode, "default")
        element_colors = self.element(symbol).get("colors", {})
        default_colors = self.defaults.get("colors", {})
        raw = (
            element_colors.get(color_key)
            or default_colors.get(color_key)
            or element_colors.get("cpk")
            or default_colors.get("cpk")
            or [140, 140, 140]
        )
        rgb = self._normalise_color(raw)
        if color_key == "monochrome" and "monochrome" not in element_colors and "monochrome" not in default_colors:
            return self._monochrome_color(rgb)
        return rgb

    @staticmethod
    def _monochrome_color(rgb: Tuple[float, float, float]) -> Tuple[float, float, float]:
        y = clamp(0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2], 0.0, 1.0)
        return (y, y, y)

    @staticmethod
    def _normalise_color(raw: Sequence[float]) -> Tuple[float, float, float]:
        if len(raw) < 3:
            raise ValueError("Color must contain at least three RGB components")
        rgb = [float(raw[0]), float(raw[1]), float(raw[2])]
        # Config files use 0-255 RGB. 0-1 RGB is still accepted for backward compatibility.
        if max(rgb) > 1.0:
            rgb = [c / 255.0 for c in rgb]
        return (clamp(rgb[0], 0.0, 1.0), clamp(rgb[1], 0.0, 1.0), clamp(rgb[2], 0.0, 1.0))


def load_element_config(path: str | Path) -> ElementStyleConfig:
    global ELEMENT_CONFIG
    ELEMENT_CONFIG = ElementStyleConfig.from_file(path)
    return ELEMENT_CONFIG


def load_default_element_config() -> ElementStyleConfig:
    try:
        return ElementStyleConfig.from_file(DEFAULT_ELEMENT_CONFIG_PATH)
    except Exception:
        _LOG.exception("Could not load element configuration: %s", DEFAULT_ELEMENT_CONFIG_PATH)
        return ElementStyleConfig.fallback()


ELEMENT_CONFIG = load_default_element_config()
