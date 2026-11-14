from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from molecule_editor.core.gto_basis import (
    ContractedGaussian,
    GTOBasis,
    PrimitiveGaussian,
    shell_function_terms,
)
from molecule_editor.core.gto_eval import evaluate_mo_values, evaluate_quadratic_form_values, regular_grid_points
from molecule_editor.native import native_module
from molecule_editor.native.gto import evaluate_mo_grid_values_native, evaluate_mo_values_native, evaluate_quadratic_grid_values_native

ROOT = Path(__file__).resolve().parents[1]


def _native_or_skip():
    native = native_module()
    if native is None:
        pytest.skip("Molevia native extension is not built in this environment")
    return native


def _append_shell(
    functions: list[ContractedGaussian],
    *,
    shell_index: int,
    shell_type: int,
    center: tuple[float, float, float],
    exponents: tuple[float, ...],
    coeffs: tuple[float, ...],
    sp_p_coeffs: tuple[float, ...] | None = None,
) -> None:
    for label, angular_terms, coeff_kind in shell_function_terms(shell_type):
        selected = sp_p_coeffs if coeff_kind == "sp_p" and sp_p_coeffs is not None else coeffs
        primitives = tuple(PrimitiveGaussian(a, c) for a, c in zip(exponents, selected))
        functions.append(
            ContractedGaussian(
                center_bohr=center,
                atom_index=0,
                shell_index=shell_index,
                function_index=len(functions),
                label=f"{shell_index}:{label}",
                angular_terms=tuple(angular_terms),
                primitives=primitives,
                shell_type=shell_type,
            )
        )


def _spdf_basis() -> GTOBasis:
    functions: list[ContractedGaussian] = []
    _append_shell(
        functions,
        shell_index=0,
        shell_type=0,
        center=(0.0, 0.0, 0.0),
        exponents=(0.19, 0.63, 1.7),
        coeffs=(0.72, -0.16, 0.045),
    )
    _append_shell(
        functions,
        shell_index=1,
        shell_type=1,
        center=(0.25, -0.15, 0.10),
        exponents=(0.16, 0.55, 1.25),
        coeffs=(0.66, 0.21, -0.035),
    )
    _append_shell(
        functions,
        shell_index=2,
        shell_type=-1,
        center=(-0.30, 0.18, -0.08),
        exponents=(0.13, 0.48),
        coeffs=(0.58, -0.12),
        sp_p_coeffs=(0.44, 0.17),
    )
    _append_shell(
        functions,
        shell_index=3,
        shell_type=2,
        center=(0.05, 0.32, -0.22),
        exponents=(0.11, 0.39),
        coeffs=(0.51, 0.14),
    )
    _append_shell(
        functions,
        shell_index=4,
        shell_type=-2,
        center=(-0.18, -0.27, 0.24),
        exponents=(0.10, 0.36),
        coeffs=(0.47, -0.09),
    )
    _append_shell(
        functions,
        shell_index=5,
        shell_type=3,
        center=(0.34, 0.08, 0.28),
        exponents=(0.09, 0.31),
        coeffs=(0.39, 0.11),
    )
    _append_shell(
        functions,
        shell_index=6,
        shell_type=-3,
        center=(-0.36, -0.04, -0.26),
        exponents=(0.085, 0.29),
        coeffs=(0.35, -0.075),
    )
    return GTOBasis(tuple(functions), n_basis_reported=len(functions))


def test_native_gto_prepares_shell_groups_and_reuses_radial_sum() -> None:
    source = (ROOT / "native" / "gto_kernels.cpp").read_text(encoding="utf-8")
    assert "struct PreparedShellGroup" in source
    assert "shell_groups" in source
    assert "eval_shell_group" in source
    assert "radial_sum" in source
    assert "same_radial_signature" in source

    radial_start = source.index("static double eval_shell_radial")
    group_start = source.index("static void eval_shell_group", radial_start)
    eval_end = source.index("PyObject* gto_mo_values", group_start)
    radial_body = source[radial_start:group_start]
    group_body = source[group_start:eval_end]
    # One radial contraction is evaluated per shell group and reused by all
    # angular components/functions in the group.
    assert "std::exp(" in radial_body
    assert "const double radial_sum = eval_shell_radial" in group_body
    assert "for (int64_t local_function" in group_body
    assert group_body.index("radial_sum") < group_body.index("for (int64_t local_function")


def test_native_shell_grouping_preserves_spdf_function_order_and_values() -> None:
    _native_or_skip()
    basis = _spdf_basis()
    n = basis.n_functions
    coeff = np.linspace(-0.43, 0.61, n, dtype=np.float64)
    points = np.asarray(
        [
            [0.0, 0.0, 0.0],
            [0.31, -0.22, 0.17],
            [-0.72, 0.41, -0.28],
            [1.05, 0.36, 0.52],
            [-1.20, -0.48, 0.33],
        ],
        dtype=np.float64,
    )

    native_values = evaluate_mo_values_native(basis, coeff, points)
    python_values = evaluate_mo_values(basis, coeff, points, cancel_check=lambda: False)
    assert native_values is not None
    assert np.allclose(native_values, python_values, rtol=5e-12, atol=5e-12)

    origin = np.asarray([-0.55, -0.45, -0.35], dtype=np.float64)
    axes = np.asarray([[0.21, 0.01, 0.0], [0.0, 0.19, -0.01], [0.01, 0.0, 0.18]], dtype=np.float64)
    dims = np.asarray([6, 5, 4], dtype=np.int64)
    native_grid = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dims)
    python_grid = evaluate_mo_values(
        basis,
        coeff,
        regular_grid_points(origin, axes, dims),
        cancel_check=lambda: False,
    )
    assert native_grid is not None
    assert np.allclose(native_grid, python_grid, rtol=5e-12, atol=5e-12)


def test_native_shell_grouping_preserves_quadratic_values() -> None:
    _native_or_skip()
    basis = _spdf_basis()
    n = basis.n_functions
    diagonal = np.linspace(0.25, 1.15, n, dtype=np.float64)
    matrix = np.diag(diagonal)
    matrix += 0.002 * (np.ones((n, n), dtype=np.float64) - np.eye(n, dtype=np.float64))
    points = np.asarray([[0.12, -0.18, 0.27], [-0.63, 0.44, 0.35]], dtype=np.float64)

    native_values = evaluate_quadratic_grid_values_native(
        basis,
        matrix,
        np.asarray([-0.3, -0.25, -0.2], dtype=np.float64),
        np.diag([0.18, 0.17, 0.16]).astype(np.float64),
        np.asarray([4, 3, 3], dtype=np.int64),
    )
    python_values = evaluate_quadratic_form_values(
        basis,
        matrix,
        regular_grid_points(
            np.asarray([-0.3, -0.25, -0.2], dtype=np.float64),
            np.diag([0.18, 0.17, 0.16]).astype(np.float64),
            np.asarray([4, 3, 3], dtype=np.int64),
        ),
        cancel_check=lambda: False,
    )
    assert native_values is not None
    assert np.allclose(native_values, python_values, rtol=8e-12, atol=8e-12)


def test_native_shell_grouping_preserves_mixed_angular_function_fallback() -> None:
    _native_or_skip()
    basis = GTOBasis(
        (
            ContractedGaussian(
                center_bohr=(0.1, -0.2, 0.05),
                atom_index=0,
                shell_index=0,
                function_index=0,
                label="mixed-L",
                angular_terms=((0.7, 0, 0, 0), (-0.2, 1, 0, 0)),
                primitives=(PrimitiveGaussian(0.2, 0.6), PrimitiveGaussian(0.8, -0.14)),
                shell_type=0,
            ),
        )
    )
    coeff = np.asarray([0.83], dtype=np.float64)
    points = np.asarray([[0.0, 0.0, 0.0], [0.4, -0.3, 0.2]], dtype=np.float64)
    native_values = evaluate_mo_values_native(basis, coeff, points)
    python_values = evaluate_mo_values(basis, coeff, points, cancel_check=lambda: False)
    assert native_values is not None
    assert np.allclose(native_values, python_values, rtol=5e-12, atol=5e-12)
