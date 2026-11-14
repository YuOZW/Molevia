from __future__ import annotations

"""Vectorized evaluation of Gaussian-type orbital basis functions."""

from typing import Iterable, Optional, Sequence

import numpy as np

from molecule_editor.config.constants import BOHR_TO_ANGSTROM
from molecule_editor.core.gto_basis import ContractedGaussian, GTOBasis, cartesian_primitive_normalization
from molecule_editor.core.performance import perf_span
from molecule_editor.native.gto import (
    evaluate_occupied_density_grid_values_native,
    evaluate_mo_grid_values_native,
    evaluate_mo_values_native,
    evaluate_quadratic_grid_values_native,
    evaluate_quadratic_values_native,
)


def evaluate_contracted_function(function: ContractedGaussian, points_bohr: np.ndarray) -> np.ndarray:
    pts = np.asarray(points_bohr, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise ValueError("points_bohr must have shape (n, 3)")
    center = np.asarray(function.center_bohr, dtype=np.float64)
    rel = pts - center.reshape(1, 3)
    x = rel[:, 0]
    y = rel[:, 1]
    z = rel[:, 2]
    r2 = x * x + y * y + z * z
    values = np.zeros(pts.shape[0], dtype=np.float64)
    for primitive in function.primitives:
        primitive_radial = np.exp(-primitive.exponent * r2)
        term_values = np.zeros_like(values)
        for factor, lx, ly, lz in function.angular_terms:
            norm = cartesian_primitive_normalization(lx, ly, lz, primitive.exponent)
            angular = np.ones_like(values)
            if lx:
                angular *= x ** int(lx)
            if ly:
                angular *= y ** int(ly)
            if lz:
                angular *= z ** int(lz)
            term_values += float(factor) * norm * angular * primitive_radial
        values += primitive.coefficient * term_values
    return values




def regular_grid_points(origin: Sequence[float], axes: Sequence[Sequence[float]], dimensions: Sequence[int]) -> np.ndarray:
    origin_arr = np.asarray(origin, dtype=np.float64).reshape(3)
    axes_arr = np.asarray(axes, dtype=np.float64).reshape(3, 3)
    dims = np.asarray(dimensions, dtype=np.int64).reshape(3)
    nx, ny, nz = [int(v) for v in dims]
    if nx <= 0 or ny <= 0 or nz <= 0:
        raise ValueError("grid dimensions must be positive")
    xs = np.arange(nx, dtype=np.float64)
    ys = np.arange(ny, dtype=np.float64)
    zs = np.arange(nz, dtype=np.float64)
    xg, yg, zg = np.meshgrid(xs, ys, zs, indexing="ij")
    return (
        origin_arr[None, :]
        + xg.ravel(order="C")[:, None] * axes_arr[0][None, :]
        + yg.ravel(order="C")[:, None] * axes_arr[1][None, :]
        + zg.ravel(order="C")[:, None] * axes_arr[2][None, :]
    )


def evaluate_basis_matrix(basis: GTOBasis, points_bohr: np.ndarray) -> np.ndarray:
    pts = np.asarray(points_bohr, dtype=np.float64)
    out = np.empty((pts.shape[0], basis.n_functions), dtype=np.float64)
    for j, function in enumerate(basis.functions):
        out[:, j] = evaluate_contracted_function(function, pts)
    return out


def angstrom_points_to_bohr(points_angstrom: np.ndarray) -> np.ndarray:
    return np.asarray(points_angstrom, dtype=np.float64) / BOHR_TO_ANGSTROM


def evaluate_mo_values(
    basis: GTOBasis,
    coefficients: Sequence[float],
    points_angstrom: np.ndarray,
    *,
    chunk_size: int = 50000,
    cancel_check: Optional[callable] = None,
) -> np.ndarray:
    coeff = np.asarray(coefficients, dtype=np.float64)
    if coeff.size != basis.n_functions:
        raise ValueError(f"coefficient count mismatch: {coeff.size} vs {basis.n_functions}")
    pts = np.asarray(points_angstrom, dtype=np.float64).reshape((-1, 3))
    if cancel_check is None:
        native_values = evaluate_mo_values_native(basis, coeff, pts)
        if native_values is not None:
            return np.asarray(native_values, dtype=np.float64)
    values = np.empty(pts.shape[0], dtype=np.float64)
    for start in range(0, pts.shape[0], max(1, int(chunk_size))):
        if cancel_check is not None and cancel_check():
            raise RuntimeError("GTO evaluation was cancelled")
        stop = min(pts.shape[0], start + max(1, int(chunk_size)))
        phi = evaluate_basis_matrix(basis, angstrom_points_to_bohr(pts[start:stop]))
        values[start:stop] = phi @ coeff
    return values


def evaluate_quadratic_form_values(
    basis: GTOBasis,
    matrix: np.ndarray,
    points_angstrom: np.ndarray,
    *,
    chunk_size: int = 20000,
    cancel_check: Optional[callable] = None,
) -> np.ndarray:
    mat = np.asarray(matrix, dtype=np.float64)
    if mat.shape != (basis.n_functions, basis.n_functions):
        raise ValueError(f"density matrix shape mismatch: {mat.shape} vs {basis.n_functions}")
    pts = np.asarray(points_angstrom, dtype=np.float64).reshape((-1, 3))
    if cancel_check is None:
        native_values = evaluate_quadratic_values_native(basis, mat, pts)
        if native_values is not None:
            return np.asarray(native_values, dtype=np.float64)
    values = np.empty(pts.shape[0], dtype=np.float64)
    for start in range(0, pts.shape[0], max(1, int(chunk_size))):
        if cancel_check is not None and cancel_check():
            raise RuntimeError("GTO evaluation was cancelled")
        stop = min(pts.shape[0], start + max(1, int(chunk_size)))
        phi = evaluate_basis_matrix(basis, angstrom_points_to_bohr(pts[start:stop]))
        values[start:stop] = np.einsum("bi,ij,bj->b", phi, mat, phi, optimize=True)
    return values


def evaluate_mo_grid_values(
    basis: GTOBasis,
    coefficients: Sequence[float],
    origin: Sequence[float],
    axes: Sequence[Sequence[float]],
    dimensions: Sequence[int],
    *,
    chunk_size: int = 50000,
    cancel_check: Optional[callable] = None,
) -> np.ndarray:
    coeff = np.asarray(coefficients, dtype=np.float64)
    if coeff.size != basis.n_functions:
        raise ValueError(f"coefficient count mismatch: {coeff.size} vs {basis.n_functions}")
    if cancel_check is None:
        with perf_span("mo.grid_native", dimensions=tuple(int(v) for v in dimensions), basis_functions=basis.n_functions):
            native_values = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dimensions)
        if native_values is not None:
            return np.asarray(native_values, dtype=np.float64)
    with perf_span("mo.grid_python", dimensions=tuple(int(v) for v in dimensions), basis_functions=basis.n_functions):
        pts = regular_grid_points(origin, axes, dimensions)
        return evaluate_mo_values(basis, coeff, pts, chunk_size=chunk_size, cancel_check=cancel_check)


def evaluate_quadratic_grid_values(
    basis: GTOBasis,
    matrix: np.ndarray,
    origin: Sequence[float],
    axes: Sequence[Sequence[float]],
    dimensions: Sequence[int],
    *,
    chunk_size: int = 20000,
    cancel_check: Optional[callable] = None,
) -> np.ndarray:
    mat = np.asarray(matrix, dtype=np.float64)
    if mat.shape != (basis.n_functions, basis.n_functions):
        raise ValueError(f"density matrix shape mismatch: {mat.shape} vs {basis.n_functions}")
    if cancel_check is None:
        native_values = evaluate_quadratic_grid_values_native(basis, mat, origin, axes, dimensions)
        if native_values is not None:
            return np.asarray(native_values, dtype=np.float64)
    pts = regular_grid_points(origin, axes, dimensions)
    return evaluate_quadratic_form_values(basis, mat, pts, chunk_size=chunk_size, cancel_check=cancel_check)


def evaluate_occupied_density_grid_values(
    basis: GTOBasis,
    coefficients: np.ndarray,
    weights: np.ndarray,
    origin: Sequence[float],
    axes: Sequence[Sequence[float]],
    dimensions: Sequence[int],
    *,
    chunk_size: int = 12000,
    cancel_check: Optional[callable] = None,
) -> np.ndarray:
    """Evaluate ``sum_i weight_i * psi_i**2`` on one regular grid.

    This is the occupied-orbital fallback for density when a formatted
    checkpoint does not contain a packed density matrix.  Evaluating each MO
    grid separately repeats the expensive basis evaluation once per occupied
    orbital; this fused path evaluates that basis once per voxel instead.
    """

    coeff = np.asarray(coefficients, dtype=np.float64)
    occ = np.asarray(weights, dtype=np.float64).reshape(-1)
    if coeff.ndim != 2 or coeff.shape[1] != basis.n_functions:
        raise ValueError(f"coefficient matrix shape mismatch: {coeff.shape} vs (*, {basis.n_functions})")
    if coeff.shape[0] != occ.size:
        raise ValueError(f"occupation count mismatch: {occ.size} vs {coeff.shape[0]}")
    if coeff.shape[0] == 0:
        return np.zeros(int(np.prod(dimensions)), dtype=np.float64)

    if cancel_check is None:
        with perf_span(
            "density.grid_native",
            dimensions=tuple(int(v) for v in dimensions),
            basis_functions=basis.n_functions,
            occupied_orbitals=int(coeff.shape[0]),
        ):
            native_values = evaluate_occupied_density_grid_values_native(basis, coeff, occ, origin, axes, dimensions)
        if native_values is not None:
            return np.asarray(native_values, dtype=np.float64)

    with perf_span(
        "density.grid_python_fused",
        dimensions=tuple(int(v) for v in dimensions),
        basis_functions=basis.n_functions,
        occupied_orbitals=int(coeff.shape[0]),
    ):
        pts = regular_grid_points(origin, axes, dimensions)
        values = np.empty(pts.shape[0], dtype=np.float64)
        # Bound the temporary phi/psi matrices to roughly 64 MiB even when the
        # caller's generic chunk size was chosen for a single MO vector.
        row_width = max(1, int(basis.n_functions + coeff.shape[0]))
        bounded_chunk = min(max(256, int(chunk_size)), max(256, 8_000_000 // row_width))
        for start in range(0, pts.shape[0], bounded_chunk):
            if cancel_check is not None and cancel_check():
                raise RuntimeError("GTO evaluation was cancelled")
            stop = min(pts.shape[0], start + bounded_chunk)
            phi = evaluate_basis_matrix(basis, angstrom_points_to_bohr(pts[start:stop]))
            psi = phi @ coeff.T
            values[start:stop] = (psi * psi) @ occ
        return values
