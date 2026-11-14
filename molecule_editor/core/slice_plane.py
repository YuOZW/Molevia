from __future__ import annotations

"""Axis-aligned slice and contour helpers for VolumeGrid objects."""

from dataclasses import dataclass
from typing import Literal, Sequence

import numpy as np

from molecule_editor.core.volume_analysis import values_as_3d, with_values_like
from molecule_editor.core.volumetric import VolumeGrid

AxisName = Literal["x", "y", "z"]


@dataclass(frozen=True)
class VolumeSlice:
    axis: AxisName
    index: int
    coordinate: float
    values: np.ndarray
    x_label: str
    y_label: str

    @property
    def scalar_range(self) -> tuple[float, float]:
        if self.values.size == 0:
            return (0.0, 0.0)
        return (float(np.min(self.values)), float(np.max(self.values)))


@dataclass(frozen=True)
class ContourPolyline:
    level: float
    points: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class ContourSet:
    slice: VolumeSlice
    levels: tuple[float, ...]
    polylines: tuple[ContourPolyline, ...]


def _axis_index(axis: AxisName) -> int:
    axis = str(axis).lower()
    if axis not in {"x", "y", "z"}:
        raise ValueError(f"unsupported slice axis: {axis}")
    return {"x": 0, "y": 1, "z": 2}[axis]


def axis_coordinate(grid: VolumeGrid, axis: AxisName, index: int) -> float:
    ai = _axis_index(axis)
    idx = int(index)
    if idx < 0 or idx >= grid.dimensions[ai]:
        raise IndexError(f"slice index {idx} outside axis {axis} with length {grid.dimensions[ai]}")
    return float(grid.origin[ai] + idx * grid.axes[ai][ai])


def slice_volume(grid: VolumeGrid, *, axis: AxisName = "z", index: int | None = None, coordinate: float | None = None) -> VolumeSlice:
    ai = _axis_index(axis)
    if index is None:
        if coordinate is None:
            index = grid.dimensions[ai] // 2
        else:
            step = float(grid.axes[ai][ai])
            if abs(step) < 1.0e-15:
                raise ValueError("slice axis step is zero")
            index = int(round((float(coordinate) - float(grid.origin[ai])) / step))
    idx = max(0, min(grid.dimensions[ai] - 1, int(index)))
    arr = values_as_3d(grid)
    if axis == "x":
        values = arr[idx, :, :]
        labels = ("y", "z")
    elif axis == "y":
        values = arr[:, idx, :]
        labels = ("x", "z")
    else:
        values = arr[:, :, idx]
        labels = ("x", "y")
    return VolumeSlice(axis=axis, index=idx, coordinate=axis_coordinate(grid, axis, idx), values=np.asarray(values, dtype=np.float32), x_label=labels[0], y_label=labels[1])


def contour_slice(volume_slice: VolumeSlice, levels: Sequence[float]) -> ContourSet:
    """Return a lightweight marching-squares-style contour summary.

    For each cell crossing a level, the returned polyline contains the cell
    center.  This is sufficient for table/preview tests and keeps the core free
    of plotting dependencies.  A future VTK/Matplotlib layer can replace this
    with exact segment geometry.
    """

    vals = np.asarray(volume_slice.values, dtype=float)
    polylines: list[ContourPolyline] = []
    if vals.ndim != 2 or vals.shape[0] < 2 or vals.shape[1] < 2:
        return ContourSet(volume_slice, tuple(float(v) for v in levels), tuple())
    for level in levels:
        pts: list[tuple[float, float]] = []
        lv = float(level)
        for i in range(vals.shape[0] - 1):
            for j in range(vals.shape[1] - 1):
                cell = vals[i:i + 2, j:j + 2]
                if float(np.min(cell)) <= lv <= float(np.max(cell)) and float(np.min(cell)) != float(np.max(cell)):
                    pts.append((i + 0.5, j + 0.5))
        if pts:
            polylines.append(ContourPolyline(lv, tuple(pts)))
    return ContourSet(volume_slice, tuple(float(v) for v in levels), tuple(polylines))


def clipping_mask(grid: VolumeGrid, *, axis: AxisName, coordinate: float, keep: Literal["below", "above"] = "below") -> VolumeGrid:
    ai = _axis_index(axis)
    arr = values_as_3d(grid).copy()
    coords = np.arange(grid.dimensions[ai], dtype=float) * float(grid.axes[ai][ai]) + float(grid.origin[ai])
    if keep == "below":
        mask = coords > float(coordinate)
    elif keep == "above":
        mask = coords < float(coordinate)
    else:
        raise ValueError("keep must be 'below' or 'above'")
    if axis == "x":
        arr[mask, :, :] = 0.0
    elif axis == "y":
        arr[:, mask, :] = 0.0
    else:
        arr[:, :, mask] = 0.0
    return with_values_like(grid, arr)
