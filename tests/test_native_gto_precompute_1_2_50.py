from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from molecule_editor.core.gto_basis import ContractedGaussian, GTOBasis, PrimitiveGaussian
from molecule_editor.core.gto_eval import (
    evaluate_mo_values,
    evaluate_quadratic_form_values,
    regular_grid_points,
)
from molecule_editor.native import native_module
from molecule_editor.native.gto import (
    evaluate_mo_grid_values_native,
    evaluate_mo_values_native,
    evaluate_quadratic_grid_values_native,
    evaluate_quadratic_values_native,
)

ROOT = Path(__file__).resolve().parents[1]


def _native_or_skip():
    native = native_module()
    if native is None:
        pytest.skip("Molevia native extension is not built in this environment")
    return native


def _mixed_basis() -> GTOBasis:
    return GTOBasis(
        (
            ContractedGaussian(
                (0.0, 0.0, 0.0),
                0,
                0,
                0,
                "S",
                ((1.0, 0, 0, 0),),
                (PrimitiveGaussian(0.35, 0.65), PrimitiveGaussian(1.4, -0.18)),
            ),
            ContractedGaussian(
                (0.2, -0.1, 0.15),
                0,
                1,
                1,
                "PX",
                ((1.0, 1, 0, 0),),
                (PrimitiveGaussian(0.28, 0.7), PrimitiveGaussian(0.95, 0.22)),
            ),
            ContractedGaussian(
                (-0.3, 0.25, -0.05),
                1,
                2,
                2,
                "D-mixed",
                ((1.0, 2, 0, 0), (-0.5, 0, 2, 0), (0.25, 0, 0, 2)),
                (PrimitiveGaussian(0.22, 0.8), PrimitiveGaussian(0.75, -0.13)),
            ),
        )
    )


def test_native_gto_kernel_precomputes_normalization_outside_voxel_loop() -> None:
    source = (ROOT / "native" / "gto_kernels.cpp").read_text(encoding="utf-8")
    assert "struct PreparedBasis" in source
    assert "prepare_basis" in source
    eval_start = source.index("static double eval_shell_radial")
    eval_end = source.index("PyObject* gto_mo_values", eval_start)
    eval_body = source[eval_start:eval_end]
    # beta 1.2.52 splits normalization into shell-radial and angular constants,
    # but both remain precomputed before point/voxel evaluation.
    assert "cartesian_norm(" not in eval_body
    assert "primitive_radial_weights" in source
    assert "angular_weights" in source
    assert "shell_radial_normalization" in source
    assert "angular_normalization" in source


def test_native_gto_precompute_keeps_point_and_grid_values_in_parity() -> None:
    _native_or_skip()
    basis = _mixed_basis()
    coeff = np.array([0.71, -0.31, 0.19], dtype=np.float64)
    matrix = np.array(
        [[1.1, 0.08, -0.02], [0.08, 0.7, 0.04], [-0.02, 0.04, 0.45]],
        dtype=np.float64,
    )
    points = np.array(
        [
            [0.0, 0.0, 0.0],
            [0.45, -0.2, 0.1],
            [-0.8, 0.35, 0.22],
            [1.2, -0.65, 0.4],
        ],
        dtype=np.float64,
    )

    mo_native = evaluate_mo_values_native(basis, coeff, points)
    mo_python = evaluate_mo_values(basis, coeff, points, cancel_check=lambda: False)
    q_native = evaluate_quadratic_values_native(basis, matrix, points)
    q_python = evaluate_quadratic_form_values(basis, matrix, points, cancel_check=lambda: False)
    assert mo_native is not None
    assert q_native is not None
    assert np.allclose(mo_native, mo_python, rtol=2e-12, atol=2e-12)
    assert np.allclose(q_native, q_python, rtol=2e-12, atol=2e-12)

    origin = np.array([-0.35, -0.25, -0.15], dtype=np.float64)
    axes = np.array([[0.22, 0.01, 0.0], [0.0, 0.19, -0.01], [0.01, 0.0, 0.17]], dtype=np.float64)
    dimensions = np.array([5, 4, 3], dtype=np.int64)
    grid_points = regular_grid_points(origin, axes, dimensions)
    mo_grid_native = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dimensions)
    q_grid_native = evaluate_quadratic_grid_values_native(basis, matrix, origin, axes, dimensions)
    mo_grid_python = evaluate_mo_values(basis, coeff, grid_points, cancel_check=lambda: False)
    q_grid_python = evaluate_quadratic_form_values(basis, matrix, grid_points, cancel_check=lambda: False)
    assert mo_grid_native is not None
    assert q_grid_native is not None
    assert np.allclose(mo_grid_native, mo_grid_python, rtol=2e-12, atol=2e-12)
    assert np.allclose(q_grid_native, q_grid_python, rtol=2e-12, atol=2e-12)
