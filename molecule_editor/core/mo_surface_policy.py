from __future__ import annotations

"""Compatibility policy for molecular-orbital surface extraction.

Beta 1.3.16 removes the user-facing smoothing/interpolation policy from
interactive molecular-orbital rendering.  The public helpers remain so older
callers and saved payloads do not crash, but every request resolves to the
direct Flying Edges pipeline and smoothing options are ignored.
"""

from dataclasses import dataclass
from typing import Any, Mapping

MESH_SMOOTH_PIPELINE = "mesh_smooth"
LEGACY_INTERPOLATED_PIPELINE = "legacy_interpolated"
DIRECT_PIPELINE = "direct"


@dataclass(frozen=True)
class MoMeshSmoothingOptions:
    enabled: bool = False
    iterations: int = 0
    pass_band: float = 0.0


def resolve_mo_surface_pipeline(value: str | None = None) -> str:
    """Return the beta-1.3.16 direct pipeline for all legacy selectors."""

    _ = value
    return DIRECT_PIPELINE


def mo_mesh_smoothing_options(settings: Mapping[str, Any] | None = None) -> MoMeshSmoothingOptions:
    """Accept deprecated smoothing payloads while intentionally ignoring them."""

    _ = settings
    return MoMeshSmoothingOptions()
