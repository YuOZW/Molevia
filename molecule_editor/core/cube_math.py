from __future__ import annotations

"""Small scalar-field arithmetic helpers for Cube/VolumeGrid data."""

from dataclasses import dataclass
from typing import Callable, Literal, Optional

import numpy as np

from molecule_editor.core.models import CubeData, Molecule
from molecule_editor.core.volume_analysis import (
    assert_compatible_grids,
    cube_to_volume_grid,
    resample_to_grid,
    values_as_3d,
    with_values_like,
)
from molecule_editor.core.volumetric import VolumeGrid

CubeOperation = Literal["add", "subtract", "multiply", "scale", "normalize", "clip"]


@dataclass(frozen=True)
class CubeMathResult:
    grid: VolumeGrid
    operation: str
    label: str
    scalar_range: tuple[float, float]

    def to_cube_data(self, mol: Optional[Molecule] = None, *, path: str = "", kind: str = "scalar") -> CubeData:
        return CubeData(path=path, image=None, scalar_range=self.scalar_range, kind=kind, label=self.label, grid=self.grid)


def _grid(obj: VolumeGrid | CubeData) -> VolumeGrid:
    if isinstance(obj, VolumeGrid):
        return obj
    return cube_to_volume_grid(obj)


def _result(grid: VolumeGrid, operation: str, label: str) -> CubeMathResult:
    return CubeMathResult(grid=grid, operation=operation, label=label, scalar_range=grid.scalar_range)


def binary_grid_operation(
    a: VolumeGrid | CubeData,
    b: VolumeGrid | CubeData,
    op: Callable[[np.ndarray, np.ndarray], np.ndarray],
    *,
    operation: str,
    label: Optional[str] = None,
    resample: bool = False,
) -> CubeMathResult:
    ga = _grid(a)
    gb = _grid(b)
    if resample:
        gb = resample_to_grid(gb, ga)
    else:
        assert_compatible_grids(ga, gb)
    out = op(values_as_3d(ga), values_as_3d(gb)).astype(np.float32)
    return _result(with_values_like(ga, out), operation, label or operation)


def add_grids(a: VolumeGrid | CubeData, b: VolumeGrid | CubeData, *, resample: bool = False) -> CubeMathResult:
    return binary_grid_operation(a, b, np.add, operation="add", label="A + B", resample=resample)


def subtract_grids(a: VolumeGrid | CubeData, b: VolumeGrid | CubeData, *, resample: bool = False) -> CubeMathResult:
    return binary_grid_operation(a, b, np.subtract, operation="subtract", label="A - B", resample=resample)


def density_difference(a: VolumeGrid | CubeData, b: VolumeGrid | CubeData, *, resample: bool = False) -> CubeMathResult:
    return binary_grid_operation(a, b, np.subtract, operation="density_difference", label="density difference", resample=resample)


def multiply_grids(a: VolumeGrid | CubeData, b: VolumeGrid | CubeData, *, resample: bool = False) -> CubeMathResult:
    return binary_grid_operation(a, b, np.multiply, operation="multiply", label="A × B", resample=resample)


def scale_grid(grid: VolumeGrid | CubeData, factor: float, *, label: Optional[str] = None) -> CubeMathResult:
    g = _grid(grid)
    out = values_as_3d(g) * float(factor)
    return _result(with_values_like(g, out), "scale", label or f"scale × {float(factor):g}")


def normalize_grid(grid: VolumeGrid | CubeData, target_abs: float = 1.0, *, label: Optional[str] = None) -> CubeMathResult:
    g = _grid(grid)
    vals = values_as_3d(g).astype(np.float64)
    max_abs = float(np.max(np.abs(vals))) if vals.size else 0.0
    if max_abs > 1.0e-15:
        vals = vals / max_abs * float(target_abs)
    return _result(with_values_like(g, vals.astype(np.float32)), "normalize", label or f"normalize to ±{target_abs:g}")


def clip_grid(grid: VolumeGrid | CubeData, vmin: Optional[float] = None, vmax: Optional[float] = None, *, label: Optional[str] = None) -> CubeMathResult:
    g = _grid(grid)
    vals = values_as_3d(g)
    lo = -np.inf if vmin is None else float(vmin)
    hi = np.inf if vmax is None else float(vmax)
    if lo > hi:
        raise ValueError("clip minimum is larger than maximum")
    out = np.clip(vals, lo, hi)
    return _result(with_values_like(g, out), "clip", label or f"clip [{lo:g}, {hi:g}]")


@dataclass(frozen=True)
class CubeMathOperationPlan:
    operation: str
    left_label: str = "A"
    right_label: str = "B"
    scale_factor: float = 1.0
    clip_min: Optional[float] = None
    clip_max: Optional[float] = None
    normalize_target_abs: float = 1.0
    resample: bool = False

    def describe(self) -> str:
        if self.operation in {"add", "subtract", "multiply", "density_difference", "spin_density_difference"}:
            return f"{self.operation}: {self.left_label}, {self.right_label}"
        if self.operation == "scale":
            return f"scale {self.left_label} × {self.scale_factor:g}"
        if self.operation == "clip":
            return f"clip {self.left_label} [{self.clip_min}, {self.clip_max}]"
        if self.operation == "normalize":
            return f"normalize {self.left_label} to ±{self.normalize_target_abs:g}"
        return self.operation


def execute_cube_math_plan(plan: CubeMathOperationPlan, left: VolumeGrid | CubeData, right: VolumeGrid | CubeData | None = None) -> CubeMathResult:
    op = str(plan.operation)
    if op == "add":
        if right is None:
            raise ValueError("add requires a right grid")
        return add_grids(left, right, resample=plan.resample)
    if op == "subtract":
        if right is None:
            raise ValueError("subtract requires a right grid")
        return subtract_grids(left, right, resample=plan.resample)
    if op == "density_difference":
        if right is None:
            raise ValueError("density_difference requires a right grid")
        return density_difference(left, right, resample=plan.resample)
    if op == "spin_density_difference":
        if right is None:
            raise ValueError("spin_density_difference requires a right grid")
        return binary_grid_operation(left, right, np.subtract, operation="spin_density_difference", label="spin density difference", resample=plan.resample)
    if op == "multiply":
        if right is None:
            raise ValueError("multiply requires a right grid")
        return multiply_grids(left, right, resample=plan.resample)
    if op == "scale":
        return scale_grid(left, plan.scale_factor)
    if op == "normalize":
        return normalize_grid(left, plan.normalize_target_abs)
    if op == "clip":
        return clip_grid(left, plan.clip_min, plan.clip_max)
    raise ValueError(f"unsupported cube math operation: {op}")
