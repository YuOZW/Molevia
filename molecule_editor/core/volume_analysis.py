from __future__ import annotations

"""Backend-neutral helpers for scalar volume grids.

The functions in this module intentionally operate on ``VolumeGrid`` rather
than VTK objects.  Rendering code can convert at the boundary, but cube math,
ESP estimates, and tests stay usable in lightweight environments.
"""

from dataclasses import dataclass
from typing import Iterable, Optional, Sequence, Tuple

import numpy as np

from molecule_editor.core.models import CubeData
from molecule_editor.core.volumetric import VolumeGrid

Vec3 = Tuple[float, float, float]


class VolumeCompatibilityError(ValueError):
    """Raised when two volume grids cannot be combined safely."""


@dataclass(frozen=True)
class VolumeMemoryEstimate:
    dimensions: Tuple[int, int, int]
    voxels: int
    scalar_bytes: int
    working_bytes: int
    message: str


@dataclass(frozen=True)
class VolumeCompatibilityReport:
    compatible: bool
    max_origin_delta: float = 0.0
    max_axis_delta: float = 0.0
    message: str = "compatible"


def values_as_3d(grid: VolumeGrid) -> np.ndarray:
    """Return grid values as an ``(nx, ny, nz)`` float32 array."""

    if grid is None:
        raise ValueError("VolumeGrid is required")
    return np.asarray(grid.values, dtype=np.float32).reshape(grid.dimensions, order="C")


def flattened_values(values: np.ndarray | Sequence[float]) -> np.ndarray:
    return np.asarray(values, dtype=np.float32).reshape(-1, order="C")


def with_values_like(grid: VolumeGrid, values: np.ndarray | Sequence[float], *, units: Optional[str] = None) -> VolumeGrid:
    """Create a new grid using geometry from ``grid`` and new scalar values."""

    return VolumeGrid(
        dimensions=grid.dimensions,
        origin=grid.origin,
        axes=grid.axes,
        values=flattened_values(values),
        units=grid.units if units is None else str(units),
    )


def estimate_volume_memory(dimensions: Sequence[int], arrays: int = 1, dtype_bytes: int = 4) -> VolumeMemoryEstimate:
    dims = tuple(int(v) for v in dimensions)
    if len(dims) != 3 or any(v <= 0 for v in dims):
        raise ValueError(f"invalid volume dimensions: {dimensions!r}")
    voxels = int(dims[0] * dims[1] * dims[2])
    scalar_bytes = int(voxels * int(dtype_bytes))
    working_bytes = int(scalar_bytes * max(1, int(arrays)))
    mib = working_bytes / (1024 * 1024)
    msg = f"grid={dims[0]}x{dims[1]}x{dims[2]} voxels={voxels:,}, work≈{mib:.1f} MiB"
    return VolumeMemoryEstimate(dims, voxels, scalar_bytes, working_bytes, msg)


def compatibility_report(a: VolumeGrid, b: VolumeGrid, *, atol: float = 1.0e-6) -> VolumeCompatibilityReport:
    if a.dimensions != b.dimensions:
        return VolumeCompatibilityReport(False, message=f"dimension mismatch: {a.dimensions} != {b.dimensions}")
    if str(a.units).lower() != str(b.units).lower():
        return VolumeCompatibilityReport(False, message=f"unit mismatch: {a.units!r} != {b.units!r}")
    origin_delta = float(np.max(np.abs(np.asarray(a.origin, dtype=float) - np.asarray(b.origin, dtype=float))))
    axes_delta = float(np.max(np.abs(np.asarray(a.axes, dtype=float) - np.asarray(b.axes, dtype=float))))
    if origin_delta > atol:
        return VolumeCompatibilityReport(False, origin_delta, axes_delta, f"origin mismatch: max Δ={origin_delta:.3g}")
    if axes_delta > atol:
        return VolumeCompatibilityReport(False, origin_delta, axes_delta, f"axis mismatch: max Δ={axes_delta:.3g}")
    return VolumeCompatibilityReport(True, origin_delta, axes_delta, "compatible")


def grids_compatible(a: VolumeGrid, b: VolumeGrid, *, atol: float = 1.0e-6) -> bool:
    return compatibility_report(a, b, atol=atol).compatible


def assert_compatible_grids(a: VolumeGrid, b: VolumeGrid, *, atol: float = 1.0e-6) -> None:
    report = compatibility_report(a, b, atol=atol)
    if not report.compatible:
        raise VolumeCompatibilityError(report.message)


def cube_to_volume_grid(cube: CubeData) -> VolumeGrid:
    """Return the backend-neutral grid for a CubeData object.

    Newer code stores ``CubeData.grid`` directly.  Older objects may only have
    a vtkImageData; in that case conversion is done lazily to avoid importing
    VTK at module import time.
    """

    if cube is None:
        raise ValueError("CubeData is required")
    if cube.grid is not None:
        return cube.grid
    if cube.image is None:
        raise ValueError("CubeData has no grid or image")
    from molecule_editor.rendering.volume import vtk_image_to_volume_grid

    return vtk_image_to_volume_grid(cube.image)


def axis_lengths(grid: VolumeGrid) -> Tuple[float, float, float]:
    return tuple(float(np.linalg.norm(np.asarray(axis, dtype=float))) for axis in grid.axes)  # type: ignore[return-value]


def is_axis_aligned(grid: VolumeGrid, *, atol: float = 1.0e-6) -> bool:
    axes = np.asarray(grid.axes, dtype=float)
    canonical = np.eye(3, dtype=float)
    for i in range(3):
        norm = float(np.linalg.norm(axes[i]))
        if norm <= atol:
            return False
        unit = axes[i] / norm
        if float(np.linalg.norm(np.cross(unit, canonical[i]))) > atol:
            return False
    return True


def grid_coordinate_arrays(grid: VolumeGrid) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    if not is_axis_aligned(grid):
        raise VolumeCompatibilityError("Only axis-aligned grids are supported for coordinate arrays")
    spacing = axis_lengths(grid)
    xs = float(grid.origin[0]) + np.arange(grid.dimensions[0], dtype=np.float64) * spacing[0]
    ys = float(grid.origin[1]) + np.arange(grid.dimensions[1], dtype=np.float64) * spacing[1]
    zs = float(grid.origin[2]) + np.arange(grid.dimensions[2], dtype=np.float64) * spacing[2]
    return xs, ys, zs


def resample_to_grid(source: VolumeGrid, target: VolumeGrid, *, method: str = "linear") -> VolumeGrid:
    """Resample an axis-aligned source grid onto target geometry.

    This intentionally implements a small, dependency-free nearest/linear
    interpolation path for cube arithmetic previews.  It is not meant to be a
    high-order scientific interpolation engine.
    """

    method = str(method or "linear").lower()
    if method not in {"nearest", "linear"}:
        raise ValueError(f"unsupported resampling method: {method}")
    if not is_axis_aligned(source) or not is_axis_aligned(target):
        raise VolumeCompatibilityError("Only axis-aligned grids can be resampled")
    src_values = values_as_3d(source)
    src_spacing = axis_lengths(source)
    tgt_x, tgt_y, tgt_z = grid_coordinate_arrays(target)
    xg, yg, zg = np.meshgrid(tgt_x, tgt_y, tgt_z, indexing="ij")
    frac_x = (xg - source.origin[0]) / src_spacing[0]
    frac_y = (yg - source.origin[1]) / src_spacing[1]
    frac_z = (zg - source.origin[2]) / src_spacing[2]

    if method == "nearest":
        xi = np.clip(np.rint(frac_x).astype(int), 0, source.dimensions[0] - 1)
        yi = np.clip(np.rint(frac_y).astype(int), 0, source.dimensions[1] - 1)
        zi = np.clip(np.rint(frac_z).astype(int), 0, source.dimensions[2] - 1)
        return with_values_like(target, src_values[xi, yi, zi])

    x0 = np.clip(np.floor(frac_x).astype(int), 0, source.dimensions[0] - 1)
    y0 = np.clip(np.floor(frac_y).astype(int), 0, source.dimensions[1] - 1)
    z0 = np.clip(np.floor(frac_z).astype(int), 0, source.dimensions[2] - 1)
    x1 = np.clip(x0 + 1, 0, source.dimensions[0] - 1)
    y1 = np.clip(y0 + 1, 0, source.dimensions[1] - 1)
    z1 = np.clip(z0 + 1, 0, source.dimensions[2] - 1)
    xd = np.clip(frac_x - x0, 0.0, 1.0)
    yd = np.clip(frac_y - y0, 0.0, 1.0)
    zd = np.clip(frac_z - z0, 0.0, 1.0)

    c000 = src_values[x0, y0, z0]
    c100 = src_values[x1, y0, z0]
    c010 = src_values[x0, y1, z0]
    c110 = src_values[x1, y1, z0]
    c001 = src_values[x0, y0, z1]
    c101 = src_values[x1, y0, z1]
    c011 = src_values[x0, y1, z1]
    c111 = src_values[x1, y1, z1]
    c00 = c000 * (1.0 - xd) + c100 * xd
    c10 = c010 * (1.0 - xd) + c110 * xd
    c01 = c001 * (1.0 - xd) + c101 * xd
    c11 = c011 * (1.0 - xd) + c111 * xd
    c0 = c00 * (1.0 - yd) + c10 * yd
    c1 = c01 * (1.0 - yd) + c11 * yd
    out = c0 * (1.0 - zd) + c1 * zd
    return with_values_like(target, out)
