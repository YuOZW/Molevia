from __future__ import annotations

"""Deterministic benchmark for the Molevia beta 1.2.56 MO display pipeline.

The synthetic path intentionally avoids repository-sized FCHK fixtures.  It measures
basis preparation, GTO scalar-grid evaluation, cache lookup, VTK conversion, the
legacy volume-interpolation cost, positive/negative Flying Edges extraction, optional
mesh smoothing, and a foreground pipeline total.  A local FCHK can be supplied for
an additional non-portable real-file timing.

Performance numbers are diagnostic output, not pytest gates.
"""

import argparse
import json
import math
import os
from pathlib import Path
import platform
import statistics
import sys
import time
from typing import Any, Callable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np

from molecule_editor.core.gto_basis import ContractedGaussian, GTOBasis, PrimitiveGaussian, shell_function_terms
from molecule_editor.core.gto_eval import evaluate_mo_grid_values
from molecule_editor.core.mo_grid_cache import MoGridCache, MoGridCacheKey
from molecule_editor.core.models import CubeData
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.native import native_module
from molecule_editor.native.gto import flatten_basis, gto_cutoff_info, gto_parallel_info
from molecule_editor.rendering.orbital_isosurface import make_orbital_isosurface_algorithm
from molecule_editor.rendering.volume import volume_grid_to_vtk_image

PRESETS: dict[str, dict[str, int]] = {
    "tiny": {"basis_functions": 12, "grid": 24},
    "small": {"basis_functions": 48, "grid": 48},
    "medium": {"basis_functions": 160, "grid": 72},
    "large": {"basis_functions": 320, "grid": 96},
}

# Controlled beta 1.2.46 measurements recorded in the implementation plan.
# These are reference values only; they are not treated as same-machine gates.
BASELINE_REFERENCE = {
    "source": "molevia_mo_isosurface_performance_implementation_plan_beta_1_2_47_to_1_2_56.md",
    "gto_grid_48_basis_72_cubed_ms": 2580.0,
    "contour_normals_72_cubed_ms": 21.4,
    "contour_normals_128_cubed_ms": 89.4,
    "contour_normals_192_cubed_ms": 268.0,
    "note": "Reference measurements from the pre-implementation controlled benchmark; not a hard gate.",
}


def _median_ms(fn: Callable[[], Any], repetitions: int) -> tuple[float, Any, list[float]]:
    times: list[float] = []
    last: Any = None
    for _ in range(max(1, int(repetitions))):
        start = time.perf_counter()
        last = fn()
        times.append((time.perf_counter() - start) * 1000.0)
    return float(statistics.median(times)), last, times


def _make_synthetic_basis(n_functions: int) -> GTOBasis:
    """Build consecutive shell groups so 1.2.52 radial reuse is exercised."""

    requested = max(1, int(n_functions))
    functions: list[ContractedGaussian] = []
    shell_index = 0
    function_index = 0
    # Alternate P/D/S/F-like groups.  Centers are in Bohr and stay within a
    # compact molecule-sized region so the cutoff has both near/far work.
    shell_cycle = (1, 2, 0, -2, 1, 3)
    while len(functions) < requested:
        shell_type = shell_cycle[shell_index % len(shell_cycle)]
        angle = shell_index * 0.71
        radius_angstrom = 1.55 + 0.25 * math.sin(shell_index * 0.37)
        bohr_per_angstrom = 1.0 / 0.529177210903
        center = (
            radius_angstrom * math.cos(angle) * bohr_per_angstrom,
            radius_angstrom * math.sin(angle) * bohr_per_angstrom,
            0.55 * math.sin(angle * 0.61) * bohr_per_angstrom,
        )
        exponents = (0.22 + 0.015 * (shell_index % 5), 0.72 + 0.04 * (shell_index % 4), 1.85)
        coefficients = (0.68, -0.21, 0.075)
        primitives = tuple(PrimitiveGaussian(a, c) for a, c in zip(exponents, coefficients))
        for label, angular_terms, _kind in shell_function_terms(shell_type):
            if len(functions) >= requested:
                break
            functions.append(
                ContractedGaussian(
                    center_bohr=center,
                    atom_index=shell_index % 12,
                    shell_index=shell_index,
                    function_index=function_index,
                    label=f"{label}{shell_index}",
                    angular_terms=tuple(angular_terms),
                    primitives=primitives,
                    shell_type=shell_type,
                )
            )
            function_index += 1
        shell_index += 1
    return GTOBasis(tuple(functions), n_basis_reported=len(functions), source="synthetic_benchmark")


def _coefficients(n: int) -> np.ndarray:
    idx = np.arange(max(1, int(n)), dtype=np.float64)
    values = np.sin(0.73 * (idx + 1.0)) + 0.37 * np.cos(1.17 * (idx + 0.4))
    values *= np.where((idx.astype(np.int64) % 2) == 0, 1.0, -1.0)
    norm = float(np.linalg.norm(values))
    return values / norm if norm > 0.0 else values


def _grid_geometry(n: int) -> tuple[np.ndarray, np.ndarray, tuple[int, int, int]]:
    n = max(8, int(n))
    extent = 8.4
    spacing = extent / float(n - 1)
    origin = np.array([-extent / 2.0] * 3, dtype=np.float64)
    axes = np.diag([spacing, spacing, spacing]).astype(np.float64)
    return origin, axes, (n, n, n)


def _normalized_signed(values: np.ndarray) -> np.ndarray:
    arr = np.asarray(values, dtype=np.float64).reshape(-1)
    max_abs = float(np.max(np.abs(arr))) if arr.size else 0.0
    if max_abs > 1.0e-14:
        arr = arr / max_abs * 0.08
    return arr.astype(np.float32)


def _component_count(poly: Any) -> int:
    from vtkmodules.vtkFiltersCore import vtkConnectivityFilter

    connectivity = vtkConnectivityFilter()
    connectivity.SetInputData(poly)
    connectivity.SetExtractionModeToAllRegions()
    connectivity.ColorRegionsOff()
    connectivity.Update()
    return int(connectivity.GetNumberOfExtractedRegions())


def _surface_stage(image: Any, value: float, *, smoothing: bool, repetitions: int) -> dict[str, Any]:
    def run() -> Any:
        algorithm = make_orbital_isosurface_algorithm(
            image,
            value,
            mesh_smoothing=smoothing,
            smoothing_iterations=8,
            smoothing_pass_band=0.12,
        )
        algorithm.Update()
        return algorithm.GetOutput()

    median, poly, samples = _median_ms(run, repetitions)
    return {
        "median_ms": median,
        "samples_ms": samples,
        "cells": int(poly.GetNumberOfCells()),
        "points": int(poly.GetNumberOfPoints()),
        "components": _component_count(poly),
        "bounds": [float(v) for v in poly.GetBounds()] if poly.GetNumberOfPoints() else [],
    }


def _legacy_interpolate(image: Any, factor: float) -> Any:
    from molecule_editor.core.fchk_visualization import _resample_image

    return _resample_image(image, (factor, factor, factor), "cubic")


def _vtk_version() -> str:
    try:
        from vtkmodules.vtkCommonCore import vtkVersion

        return str(vtkVersion.GetVTKVersion())
    except Exception:
        return "unavailable"


def _cache_stage(cube: CubeData, repetitions: int) -> tuple[dict[str, Any], dict[str, Any]]:
    cache = MoGridCache(max_entries=12)
    key = MoGridCacheKey(
        document_id=1,
        source_identity="synthetic:beta_1_2_56",
        geometry_signature="synthetic",
        orbital_index=1,
        spin="Alpha",
        coefficient_signature="synthetic",
        basis_revision="1",
        grid_signature="synthetic",
    )
    cache.put(key, cube)

    def lookup() -> CubeData | None:
        return cache.get(key)

    median, hit, samples = _median_ms(lookup, max(3, repetitions * 10))
    stage = {"median_ms": median, "samples_ms": samples, "hit": hit is cube}
    workflows = {
        "cached_redisplay": {"cache_hit": hit is cube, "grid_recomputed": False},
        "isovalue_only_change": {"cache_hit": hit is cube, "grid_recomputed": False},
    }
    return stage, workflows


def _benchmark_synthetic(preset: str, repetitions: int, legacy_factor: float) -> dict[str, Any]:
    config = PRESETS[preset]
    n_basis = int(config["basis_functions"])
    n_grid = int(config["grid"])
    basis = _make_synthetic_basis(n_basis)
    coefficients = _coefficients(basis.n_functions)
    origin, axes, dims = _grid_geometry(n_grid)

    # Warm native imports/thread runtime before timing.
    flatten_basis(basis)
    evaluate_mo_grid_values(basis, coefficients, origin, axes, (8, 8, 8))

    basis_ms, _flat, basis_samples = _median_ms(lambda: flatten_basis(basis), repetitions)
    grid_ms, raw_values, grid_samples = _median_ms(
        lambda: evaluate_mo_grid_values(basis, coefficients, origin, axes, dims), repetitions
    )
    values = _normalized_signed(np.asarray(raw_values))
    min_value = float(np.min(values))
    max_value = float(np.max(values))
    two_sided = min_value < 0.0 < max_value
    if not two_sided:
        raise RuntimeError("synthetic benchmark did not produce a signed orbital field")
    iso = max(1.0e-5, 0.18 * min(abs(min_value), abs(max_value)))
    grid = VolumeGrid(
        dimensions=dims,
        origin=tuple(float(v) for v in origin),
        axes=tuple(tuple(float(v) for v in row) for row in axes),
        values=values,
        units="angstrom",
    )

    vtk_ms, image, vtk_samples = _median_ms(lambda: volume_grid_to_vtk_image(grid, "mo_benchmark"), repetitions)
    interpolation_ms, interpolated, interpolation_samples = _median_ms(
        lambda: _legacy_interpolate(image, legacy_factor), repetitions
    )

    pos = _surface_stage(image, +iso, smoothing=False, repetitions=repetitions)
    neg = _surface_stage(image, -iso, smoothing=False, repetitions=repetitions)
    smooth_pos = _surface_stage(image, +iso, smoothing=True, repetitions=repetitions)
    smooth_neg = _surface_stage(image, -iso, smoothing=True, repetitions=repetitions)
    legacy_pos = _surface_stage(interpolated, +iso, smoothing=False, repetitions=repetitions)
    legacy_neg = _surface_stage(interpolated, -iso, smoothing=False, repetitions=repetitions)

    cube = CubeData(
        path="benchmark://synthetic/mo",
        image=image,
        scalar_range=(min_value, max_value),
        kind="molecular_orbital",
        grid=grid,
    )
    cache_stage, workflows = _cache_stage(cube, repetitions)

    def total_foreground() -> tuple[int, int]:
        current_values = _normalized_signed(evaluate_mo_grid_values(basis, coefficients, origin, axes, dims))
        current_grid = VolumeGrid(
            dimensions=dims,
            origin=grid.origin,
            axes=grid.axes,
            values=current_values,
            units="angstrom",
        )
        current_image = volume_grid_to_vtk_image(current_grid, "mo_total")
        positive = make_orbital_isosurface_algorithm(current_image, +iso, mesh_smoothing=True)
        negative = make_orbital_isosurface_algorithm(current_image, -iso, mesh_smoothing=True)
        positive.Update()
        negative.Update()
        return int(positive.GetOutput().GetNumberOfCells()), int(negative.GetOutput().GetNumberOfCells())

    total_ms, total_cells, total_samples = _median_ms(total_foreground, repetitions)
    legacy_surface_total = interpolation_ms + float(legacy_pos["median_ms"]) + float(legacy_neg["median_ms"])
    current_surface_total = float(smooth_pos["median_ms"]) + float(smooth_neg["median_ms"])

    return {
        "config": {
            "basis_functions": basis.n_functions,
            "grid_dimensions": list(dims),
            "voxels": int(np.prod(dims)),
            "isovalue": iso,
            "legacy_interpolation_factor": float(legacy_factor),
        },
        "current": {
            "basis_prepare": {"median_ms": basis_ms, "samples_ms": basis_samples},
            "gto_grid": {"median_ms": grid_ms, "samples_ms": grid_samples},
            "cache_lookup": cache_stage,
            "grid_to_vtk": {"median_ms": vtk_ms, "samples_ms": vtk_samples},
            "interpolation": {"median_ms": interpolation_ms, "samples_ms": interpolation_samples},
            "isosurface_positive": pos,
            "isosurface_negative": neg,
            "mesh_smoothing": {
                "median_ms": float(smooth_pos["median_ms"]) + float(smooth_neg["median_ms"]),
                "positive": smooth_pos,
                "negative": smooth_neg,
            },
            "total_foreground": {"median_ms": total_ms, "samples_ms": total_samples, "cells": list(total_cells)},
        },
        "legacy_display_reference": {
            "interpolation_ms": interpolation_ms,
            "positive_isosurface": legacy_pos,
            "negative_isosurface": legacy_neg,
            "surface_pipeline_total_ms": legacy_surface_total,
        },
        "current_display": {
            "surface_pipeline_total_ms": current_surface_total,
            "legacy_to_current_surface_speedup": (
                legacy_surface_total / current_surface_total if current_surface_total > 0.0 else None
            ),
            "positive_components_match_legacy": smooth_pos["components"] == legacy_pos["components"],
            "negative_components_match_legacy": smooth_neg["components"] == legacy_neg["components"],
        },
        "workflows": workflows,
    }


def _benchmark_real_fchk(path: Path, mo_index: int | None, repetitions: int) -> dict[str, Any]:
    from molecule_editor.core.fchk import make_fchk_orbital_preview_cube, read_fchk

    mol = read_fchk(str(path))
    orbitals = list(((mol.metadata.get("fchk") or {}).get("orbitals") or []))
    if not orbitals:
        raise RuntimeError("FCHK contains no orbital records")
    if mo_index is None:
        occupied = [item for item in orbitals if float(item.get("occupation") or 0.0) > 0.0]
        orbital = occupied[-1] if occupied else orbitals[len(orbitals) // 2]
    else:
        matches = [item for item in orbitals if int(item.get("index") or -1) == int(mo_index)]
        if not matches:
            raise RuntimeError(f"MO index {mo_index} was not found in {path}")
        orbital = matches[0]

    def run() -> CubeData:
        return make_fchk_orbital_preview_cube(
            mol,
            orbital,
            grid_spacing=0.35,
            padding=3.0,
            max_axis_points=72,
            interpolation_factor=1,
            interpolation_enabled=False,
        )

    median, cube, samples = _median_ms(run, repetitions)
    return {
        "path": str(path),
        "mo_index": int(orbital.get("index") or -1),
        "spin": str(orbital.get("spin") or orbital.get("spin_label") or ""),
        "median_ms": median,
        "samples_ms": samples,
        "scalar_range": [float(v) for v in cube.scalar_range],
        "dimensions": list(cube.image.GetDimensions()),
    }


def run_benchmark(
    *,
    preset: str = "medium",
    repetitions: int = 3,
    legacy_factor: float = 2.0,
    fchk: Path | None = None,
    mo_index: int | None = None,
) -> dict[str, Any]:
    synthetic = _benchmark_synthetic(preset, repetitions, legacy_factor)
    native = native_module()
    payload: dict[str, Any] = {
        "schema_version": 1,
        "benchmark": "mo_pipeline",
        "release": "beta 1.2.56",
        "preset": preset,
        "repetitions": max(1, int(repetitions)),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "numpy": np.__version__,
            "vtk": _vtk_version(),
        },
        "native": {
            "available": native is not None,
            "parallel": gto_parallel_info(),
            "cutoff": gto_cutoff_info(),
        },
        "baseline_reference": BASELINE_REFERENCE,
        **synthetic,
    }
    if fchk is not None:
        payload["real_fchk"] = _benchmark_real_fchk(fchk, mo_index, max(1, int(repetitions)))
    return payload


def _markdown(payload: dict[str, Any]) -> str:
    current = payload["current"]
    legacy = payload["legacy_display_reference"]
    display = payload["current_display"]
    config = payload["config"]
    lines = [
        "# Molevia beta 1.2.56 MO pipeline benchmark",
        "",
        f"- Preset: `{payload['preset']}`",
        f"- Basis functions: {config['basis_functions']}",
        f"- Grid: {'x'.join(str(v) for v in config['grid_dimensions'])}",
        f"- Native available: {payload['native']['available']}",
        f"- OpenMP: {payload['native']['parallel']['openmp_enabled']} / threads={payload['native']['parallel']['selected_threads']}",
        f"- Cutoff: {payload['native']['cutoff']}",
        "",
        "| Stage | Median ms |",
        "|---|---:|",
        f"| basis_prepare | {current['basis_prepare']['median_ms']:.3f} |",
        f"| gto_grid | {current['gto_grid']['median_ms']:.3f} |",
        f"| cache_lookup | {current['cache_lookup']['median_ms']:.6f} |",
        f"| grid_to_vtk | {current['grid_to_vtk']['median_ms']:.3f} |",
        f"| legacy interpolation | {current['interpolation']['median_ms']:.3f} |",
        f"| Flying Edges +iso | {current['isosurface_positive']['median_ms']:.3f} |",
        f"| Flying Edges -iso | {current['isosurface_negative']['median_ms']:.3f} |",
        f"| current smoothed surfaces (+/- combined) | {current['mesh_smoothing']['median_ms']:.3f} |",
        f"| total foreground (renderer excluded) | {current['total_foreground']['median_ms']:.3f} |",
        "",
        f"Legacy interpolated display surface path: **{legacy['surface_pipeline_total_ms']:.3f} ms**",
        f"Current mesh-smoothed display surface path: **{display['surface_pipeline_total_ms']:.3f} ms**",
        f"Display-surface path speedup: **{display['legacy_to_current_surface_speedup']:.2f}x**",
        "",
        "Cached redisplay and isovalue-only changes reuse the scalar grid; the benchmark records `grid_recomputed=false` for both workflows.",
        "",
        "The beta 1.2.46 values embedded in the JSON are reference measurements from the implementation plan, not same-run hard gates.",
    ]
    if "real_fchk" in payload:
        real = payload["real_fchk"]
        lines.extend(["", "## Optional local FCHK", "", f"- `{real['path']}` MO {real['mo_index']}: {real['median_ms']:.3f} ms"])
    return "\n".join(lines) + "\n"


def _print_human(payload: dict[str, Any]) -> None:
    current = payload["current"]
    print(f"Molevia {payload['release']} MO benchmark [{payload['preset']}]")
    print(f"basis={payload['config']['basis_functions']} grid={payload['config']['grid_dimensions']}")
    print(f"gto_grid={current['gto_grid']['median_ms']:.3f} ms")
    print(f"grid_to_vtk={current['grid_to_vtk']['median_ms']:.3f} ms")
    print(f"surface_current={payload['current_display']['surface_pipeline_total_ms']:.3f} ms")
    print(f"surface_legacy={payload['legacy_display_reference']['surface_pipeline_total_ms']:.3f} ms")
    print(f"surface_speedup={payload['current_display']['legacy_to_current_surface_speedup']:.2f}x")
    print(f"total_foreground={current['total_foreground']['median_ms']:.3f} ms (renderer excluded)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preset", choices=tuple(PRESETS), default="medium")
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--legacy-factor", type=float, default=2.0)
    parser.add_argument("--fchk", type=Path, help="Optional local FCHK for a non-portable real-file timing")
    parser.add_argument("--mo-index", type=int, help="1-based MO index for --fchk; defaults near HOMO")
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--markdown-out", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.repetitions < 1:
        parser.error("--repetitions must be >= 1")
    if args.legacy_factor < 1.0:
        parser.error("--legacy-factor must be >= 1.0")
    if args.fchk is not None and not args.fchk.is_file():
        parser.error(f"--fchk does not exist: {args.fchk}")

    payload = run_benchmark(
        preset=args.preset,
        repetitions=args.repetitions,
        legacy_factor=args.legacy_factor,
        fchk=args.fchk,
        mo_index=args.mo_index,
    )
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.markdown_out:
        args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_out.write_text(_markdown(payload), encoding="utf-8")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        _print_human(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
