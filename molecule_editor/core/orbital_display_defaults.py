from __future__ import annotations

"""Shared numerical/display defaults for orbital and density analysis.

The values in this module intentionally avoid Qt/VTK dependencies so the
physical density contract can be tested independently from the GUI.
"""

from typing import Any, Dict


RECOMMENDED_ELECTRON_DENSITY_ISOVALUE = 0.001
DEFAULT_SPIN_DENSITY_ISOVALUE = 0.005
DEFAULT_MOLECULAR_ORBITAL_ISOVALUE = 0.020
DENSITY_SCALAR_UNITS = "e/bohr^3"

DEFAULT_ISOVALUE_BY_DATA_KIND: Dict[str, float] = {
    "molecular_orbital": DEFAULT_MOLECULAR_ORBITAL_ISOVALUE,
    "electron_density": RECOMMENDED_ELECTRON_DENSITY_ISOVALUE,
    "spin_density": DEFAULT_SPIN_DENSITY_ISOVALUE,
}

# Volumetric quality presets share the same per-axis safety cap.  Older builds
# used 104/72/48 point caps for High/Medium/Low.  On a large or elongated
# molecule those caps could dominate the requested spacing, so changing quality
# changed the *effective* spacing (and occasionally the surface topology) rather
# than only the sampling resolution.  A common cap keeps the physical extent and
# safety rule identical across qualities; GridSpec.max_voxels remains the common
# memory guard for truly large 3-D systems.
_COMMON_VOLUMETRIC_MAX_AXIS_POINTS = 160

MO_QUALITY_PRESETS: Dict[str, Dict[str, Any]] = {
    "High": {"grid_spacing": 0.25, "padding": 3.0, "max_axis_points": _COMMON_VOLUMETRIC_MAX_AXIS_POINTS},
    "Medium": {"grid_spacing": 0.35, "padding": 3.0, "max_axis_points": _COMMON_VOLUMETRIC_MAX_AXIS_POINTS},
    "Low": {"grid_spacing": 0.55, "padding": 3.0, "max_axis_points": _COMMON_VOLUMETRIC_MAX_AXIS_POINTS},
}

DENSITY_QUALITY_PRESETS: Dict[str, Dict[str, Any]] = {
    "High": {"grid_spacing": 0.25, "padding": 3.0, "max_axis_points": _COMMON_VOLUMETRIC_MAX_AXIS_POINTS},
    "Medium": {"grid_spacing": 0.35, "padding": 3.0, "max_axis_points": _COMMON_VOLUMETRIC_MAX_AXIS_POINTS},
    "Low": {"grid_spacing": 0.55, "padding": 3.0, "max_axis_points": _COMMON_VOLUMETRIC_MAX_AXIS_POINTS},
}

# Backward-compatible public name used by older tests/plugins for MO quality.
QUALITY_PRESETS = MO_QUALITY_PRESETS


def quality_presets_for_data_kind(data_kind: str) -> Dict[str, Dict[str, Any]]:
    kind = str(data_kind or "molecular_orbital")
    if kind in {"electron_density", "spin_density"}:
        return DENSITY_QUALITY_PRESETS
    return MO_QUALITY_PRESETS
