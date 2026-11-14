from __future__ import annotations

"""Workflow helpers for Cube arithmetic UI and VolumeCache integration.

The numerical operations remain in :mod:`molecule_editor.core.cube_math`.
This module adds cache-entry descriptions, provenance, and result lifecycle
without importing Qt or VTK so the behavior is testable in lightweight
environments.
"""

from dataclasses import dataclass
from typing import Any, Optional

from molecule_editor.core.cube_math import CubeMathOperationPlan, CubeMathResult, execute_cube_math_plan
from molecule_editor.core.models import CubeData
from molecule_editor.core.volume_analysis import (
    VolumeCompatibilityReport,
    compatibility_report,
    cube_to_volume_grid,
    estimate_volume_memory,
)
from molecule_editor.core.volume_cache import VolumeCache, VolumeCacheEntry


CUBE_MATH_OPERATION_LABELS: dict[str, str] = {
    "add": "加算 A + B",
    "subtract": "差分 A - B",
    "density_difference": "電子密度差",
    "spin_density_difference": "スピン密度差",
    "multiply": "乗算 A × B",
    "scale": "定数倍",
    "normalize": "正規化",
    "clip": "範囲クリップ",
}

BINARY_CUBE_MATH_OPERATIONS = frozenset({
    "add",
    "subtract",
    "density_difference",
    "spin_density_difference",
    "multiply",
})


@dataclass(frozen=True)
class CubeMathVolumeInfo:
    key_text: str
    label: str
    kind: str
    dimensions: tuple[int, int, int]
    origin: tuple[float, float, float]
    axes: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]
    scalar_range: tuple[float, float]
    units: str
    memory_message: str


@dataclass(frozen=True)
class CubeMathProvenance:
    input_a_key: str
    input_b_key: str
    operation: str
    parameters: tuple[tuple[str, str], ...]
    resampled: bool

    def as_metadata(self) -> dict[str, Any]:
        return {
            "input_a_key": self.input_a_key,
            "input_b_key": self.input_b_key,
            "operation": self.operation,
            "parameters": {key: value for key, value in self.parameters},
            "resampled": bool(self.resampled),
        }

    def note(self) -> str:
        pieces = [
            f"input_a={self.input_a_key}",
            f"operation={self.operation}",
        ]
        if self.input_b_key:
            pieces.insert(1, f"input_b={self.input_b_key}")
        if self.parameters:
            pieces.append("parameters=" + ",".join(f"{k}:{v}" for k, v in self.parameters))
        pieces.append(f"resampled={'true' if self.resampled else 'false'}")
        return "; ".join(pieces)

    def tags(self) -> tuple[str, ...]:
        tags = ["cube-math", f"operation:{self.operation}"]
        if self.resampled:
            tags.append("resampled")
        return tuple(tags)


@dataclass(frozen=True)
class PreparedCubeMathResult:
    result: CubeMathResult
    cube: CubeData
    provenance: CubeMathProvenance
    memory_message: str


def describe_volume_entry(entry: VolumeCacheEntry) -> CubeMathVolumeInfo:
    grid = cube_to_volume_grid(entry.cube)
    estimate = estimate_volume_memory(grid.dimensions)
    return CubeMathVolumeInfo(
        key_text=entry.key.as_text(),
        label=str(entry.cube.label or entry.key.label or entry.key.as_text()),
        kind=str(entry.key.kind or entry.cube.kind or "scalar"),
        dimensions=grid.dimensions,
        origin=grid.origin,
        axes=grid.axes,
        scalar_range=grid.scalar_range,
        units=str(grid.units),
        memory_message=estimate.message,
    )


def compatibility_for_entries(left: VolumeCacheEntry, right: VolumeCacheEntry) -> VolumeCompatibilityReport:
    return compatibility_report(cube_to_volume_grid(left.cube), cube_to_volume_grid(right.cube))


def _plan_parameters(plan: CubeMathOperationPlan) -> tuple[tuple[str, str], ...]:
    op = str(plan.operation)
    params: list[tuple[str, str]] = []
    if op == "scale":
        params.append(("scale_factor", f"{float(plan.scale_factor):.12g}"))
    elif op == "normalize":
        params.append(("normalize_target_abs", f"{float(plan.normalize_target_abs):.12g}"))
    elif op == "clip":
        params.append(("clip_min", "" if plan.clip_min is None else f"{float(plan.clip_min):.12g}"))
        params.append(("clip_max", "" if plan.clip_max is None else f"{float(plan.clip_max):.12g}"))
    return tuple(params)


def default_result_label(plan: CubeMathOperationPlan, left: VolumeCacheEntry, right: Optional[VolumeCacheEntry] = None) -> str:
    op_label = CUBE_MATH_OPERATION_LABELS.get(str(plan.operation), str(plan.operation))
    a_label = str(left.cube.label or left.key.label or "A")
    b_label = str(right.cube.label or right.key.label or "B") if right is not None else ""
    if str(plan.operation) in BINARY_CUBE_MATH_OPERATIONS:
        return f"{op_label}: {a_label} / {b_label}"
    return f"{op_label}: {a_label}"


def execute_cube_math_entries(
    plan: CubeMathOperationPlan,
    left: VolumeCacheEntry,
    right: Optional[VolumeCacheEntry] = None,
    *,
    result_label: str = "",
) -> PreparedCubeMathResult:
    operation = str(plan.operation)
    if operation in BINARY_CUBE_MATH_OPERATIONS and right is None:
        raise ValueError(f"{operation} requires Volume B")

    result = execute_cube_math_plan(plan, left.cube, right.cube if right is not None else None)
    label = str(result_label or "").strip() or default_result_label(plan, left, right)
    cube = result.to_cube_data(path="", kind="cube_math")
    cube.label = label

    provenance = CubeMathProvenance(
        input_a_key=left.key.as_text(),
        input_b_key=right.key.as_text() if right is not None else "",
        operation=operation,
        parameters=_plan_parameters(plan),
        resampled=bool(plan.resample and operation in BINARY_CUBE_MATH_OPERATIONS),
    )
    cube.render_options = dict(cube.render_options or {})
    cube.render_options["cube_math"] = provenance.as_metadata()
    memory_message = estimate_volume_memory(cube_to_volume_grid(cube).dimensions).message
    return PreparedCubeMathResult(result=result, cube=cube, provenance=provenance, memory_message=memory_message)


def register_cube_math_result(cache: VolumeCache, prepared: PreparedCubeMathResult) -> VolumeCacheEntry:
    """Register a prepared result while retaining operation provenance."""

    return cache.put_cube(
        prepared.cube,
        source_id="cube_math",
        kind="cube_math",
        label=prepared.cube.label or prepared.result.label,
        note=prepared.provenance.note(),
        tags=prepared.provenance.tags(),
        replace=True,
    )
