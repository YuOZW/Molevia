from __future__ import annotations

from functools import lru_cache
from typing import Any

import numpy as np

from molecule_editor.core.gto_basis import BOHR_TO_ANGSTROM, GTOBasis
from molecule_editor.native import native_module, record_native_call


@lru_cache(maxsize=64)
def _flatten_basis_cached(basis_id: int, signature: tuple[Any, ...]) -> tuple[np.ndarray, ...]:
    # The actual basis object is not recoverable from its id here; this helper is
    # kept only to make accidental external calls obvious.  Use flatten_basis().
    raise RuntimeError("internal cache sentinel should not be called directly")


def flatten_basis(basis: GTOBasis) -> tuple[np.ndarray, ...]:
    centers: list[tuple[float, float, float]] = []
    primitive_offsets = [0]
    primitive_exponents: list[float] = []
    primitive_coefficients: list[float] = []
    angular_offsets = [0]
    angular_factors: list[float] = []
    angular_lx: list[int] = []
    angular_ly: list[int] = []
    angular_lz: list[int] = []
    for cg in basis.functions:
        centers.append(tuple(float(v) for v in cg.center_bohr))
        for prim in cg.primitives:
            primitive_exponents.append(float(prim.exponent))
            primitive_coefficients.append(float(prim.coefficient))
        primitive_offsets.append(len(primitive_exponents))
        for factor, lx, ly, lz in cg.angular_terms:
            angular_factors.append(float(factor))
            angular_lx.append(int(lx))
            angular_ly.append(int(ly))
            angular_lz.append(int(lz))
        angular_offsets.append(len(angular_factors))
    return (
        np.asarray(centers, dtype=np.float64).reshape((-1, 3)),
        np.asarray(primitive_offsets, dtype=np.int64),
        np.asarray(primitive_exponents, dtype=np.float64),
        np.asarray(primitive_coefficients, dtype=np.float64),
        np.asarray(angular_offsets, dtype=np.int64),
        np.asarray(angular_factors, dtype=np.float64),
        np.asarray(angular_lx, dtype=np.int64),
        np.asarray(angular_ly, dtype=np.int64),
        np.asarray(angular_lz, dtype=np.int64),
    )


def gto_parallel_info() -> dict[str, int | bool]:
    native = native_module()
    if native is None or not hasattr(native, "gto_parallel_info"):
        return {
            "openmp_enabled": False,
            "max_threads": 1,
            "selected_threads": 1,
            "thread_cap": 1,
        }
    try:
        info = dict(native.gto_parallel_info())
    except Exception:
        return {
            "openmp_enabled": False,
            "max_threads": 1,
            "selected_threads": 1,
            "thread_cap": 1,
        }
    return {
        "openmp_enabled": bool(info.get("openmp_enabled", False)),
        "max_threads": max(1, int(info.get("max_threads", 1))),
        "selected_threads": max(1, int(info.get("selected_threads", 1))),
        "thread_cap": max(1, int(info.get("thread_cap", 1))),
    }



def gto_cutoff_info() -> dict[str, float | bool]:
    native = native_module()
    if native is None or not hasattr(native, "gto_cutoff_info"):
        return {"enabled": False, "epsilon": 0.0}
    try:
        info = dict(native.gto_cutoff_info())
    except Exception:
        return {"enabled": False, "epsilon": 0.0}
    return {
        "enabled": bool(info.get("enabled", False)),
        "epsilon": max(0.0, float(info.get("epsilon", 0.0))),
    }

def evaluate_mo_values_native(basis: GTOBasis, coefficients: Any, points_angstrom: Any) -> np.ndarray | None:
    native = native_module()
    if native is None:
        record_native_call("gto_mo_values", "fallback")
        return None
    coeff = np.asarray(coefficients, dtype=np.float64)
    pts = np.asarray(points_angstrom, dtype=np.float64)
    try:
        values = native.gto_mo_values(*flatten_basis(basis), coeff, pts, float(BOHR_TO_ANGSTROM))
    except Exception:
        record_native_call("gto_mo_values", "error_fallback")
        return None
    record_native_call("gto_mo_values", "native")
    return values


def evaluate_quadratic_values_native(basis: GTOBasis, matrix: Any, points_angstrom: Any) -> np.ndarray | None:
    native = native_module()
    if native is None:
        record_native_call("gto_quadratic_values", "fallback")
        return None
    mat = np.asarray(matrix, dtype=np.float64)
    pts = np.asarray(points_angstrom, dtype=np.float64)
    try:
        values = native.gto_quadratic_values(*flatten_basis(basis), mat, pts, float(BOHR_TO_ANGSTROM))
    except Exception:
        record_native_call("gto_quadratic_values", "error_fallback")
        return None
    record_native_call("gto_quadratic_values", "native")
    return values


def _regular_grid_args(origin: Any, axes: Any, dimensions: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    origin_arr = np.asarray(origin, dtype=np.float64).reshape(3)
    axes_arr = np.asarray(axes, dtype=np.float64).reshape(3, 3)
    dims_arr = np.asarray(dimensions, dtype=np.int64).reshape(3)
    return origin_arr, axes_arr, dims_arr


def evaluate_mo_grid_values_native(basis: GTOBasis, coefficients: Any, origin: Any, axes: Any, dimensions: Any) -> np.ndarray | None:
    native = native_module()
    if native is None:
        record_native_call("gto_mo_values_grid", "fallback")
        return None
    coeff = np.asarray(coefficients, dtype=np.float64)
    origin_arr, axes_arr, dims_arr = _regular_grid_args(origin, axes, dimensions)
    try:
        values = native.gto_mo_values_grid(*flatten_basis(basis), coeff, origin_arr, axes_arr, dims_arr, float(BOHR_TO_ANGSTROM))
    except Exception:
        record_native_call("gto_mo_values_grid", "error_fallback")
        return None
    record_native_call("gto_mo_values_grid", "native")
    return values


def evaluate_quadratic_grid_values_native(basis: GTOBasis, matrix: Any, origin: Any, axes: Any, dimensions: Any) -> np.ndarray | None:
    native = native_module()
    if native is None:
        record_native_call("gto_quadratic_values_grid", "fallback")
        return None
    mat = np.asarray(matrix, dtype=np.float64)
    origin_arr, axes_arr, dims_arr = _regular_grid_args(origin, axes, dimensions)
    try:
        values = native.gto_quadratic_values_grid(*flatten_basis(basis), mat, origin_arr, axes_arr, dims_arr, float(BOHR_TO_ANGSTROM))
    except Exception:
        record_native_call("gto_quadratic_values_grid", "error_fallback")
        return None
    record_native_call("gto_quadratic_values_grid", "native")
    return values


def evaluate_occupied_density_grid_values_native(
    basis: GTOBasis,
    coefficients: Any,
    weights: Any,
    origin: Any,
    axes: Any,
    dimensions: Any,
) -> np.ndarray | None:
    """Use the optional fused occupied-orbital density kernel when available."""

    native = native_module()
    if native is None or not hasattr(native, "gto_occupied_density_grid"):
        record_native_call("gto_occupied_density_grid", "fallback")
        return None
    coeff = np.asarray(coefficients, dtype=np.float64)
    occ = np.asarray(weights, dtype=np.float64)
    origin_arr, axes_arr, dims_arr = _regular_grid_args(origin, axes, dimensions)
    try:
        values = native.gto_occupied_density_grid(*flatten_basis(basis), coeff, occ, origin_arr, axes_arr, dims_arr, float(BOHR_TO_ANGSTROM))
    except Exception:
        record_native_call("gto_occupied_density_grid", "error_fallback")
        return None
    record_native_call("gto_occupied_density_grid", "native")
    return values
