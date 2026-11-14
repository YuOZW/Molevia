from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from molecule_editor.core.gto_basis import ContractedGaussian, GTOBasis, PrimitiveGaussian
from molecule_editor.native import native_module
from molecule_editor.native.gto import (
    evaluate_mo_grid_values_native,
    evaluate_quadratic_grid_values_native,
    gto_parallel_info,
)

ROOT = Path(__file__).resolve().parents[1]


def _basis() -> GTOBasis:
    return GTOBasis(
        (
            ContractedGaussian(
                (0.0, 0.0, 0.0), 0, 0, 0, "S", ((1.0, 0, 0, 0),),
                (PrimitiveGaussian(0.22, 0.7), PrimitiveGaussian(0.9, -0.13)),
            ),
            ContractedGaussian(
                (0.3, -0.2, 0.1), 0, 1, 1, "P", ((1.0, 1, 0, 0),),
                (PrimitiveGaussian(0.18, 0.65), PrimitiveGaussian(0.75, 0.21)),
            ),
            ContractedGaussian(
                (-0.25, 0.15, -0.1), 1, 2, 2, "D", ((1.0, 2, 0, 0), (-0.4, 0, 2, 0)),
                (PrimitiveGaussian(0.16, 0.58), PrimitiveGaussian(0.62, -0.11)),
            ),
        )
    )


def test_native_gto_grid_kernel_parallelizes_outer_voxel_loop_only() -> None:
    source = (ROOT / "native" / "gto_kernels.cpp").read_text(encoding="utf-8")
    assert "MOLEVIA_USE_OPENMP" in source
    assert "#pragma omp parallel for" in source
    assert "gto_thread_count" in source

    mo_start = source.index("PyObject* gto_mo_values_grid")
    quad_start = source.index("PyObject* gto_quadratic_values_grid")
    mo_body = source[mo_start:quad_start]
    quad_body = source[quad_start:]
    assert "#pragma omp parallel for" in mo_body
    assert "#pragma omp parallel for" in quad_body


def test_native_gto_parallel_info_is_available_and_sane() -> None:
    info = gto_parallel_info()
    assert set(info) >= {"openmp_enabled", "max_threads", "selected_threads", "thread_cap"}
    assert isinstance(info["openmp_enabled"], bool)
    assert int(info["max_threads"]) >= 1
    assert int(info["selected_threads"]) >= 1
    assert int(info["thread_cap"]) >= 1


def test_native_gto_parallel_grid_matches_single_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    native = native_module()
    if native is None:
        pytest.skip("Molevia native extension is not built in this environment")

    basis = _basis()
    coeff = np.asarray([0.73, -0.29, 0.17], dtype=np.float64)
    origin = np.asarray([-0.6, -0.5, -0.4], dtype=np.float64)
    axes = np.asarray([[0.11, 0.0, 0.0], [0.0, 0.10, 0.0], [0.0, 0.0, 0.09]], dtype=np.float64)
    dims = np.asarray([18, 16, 14], dtype=np.int64)

    monkeypatch.setenv("MOLEVIA_GTO_THREADS", "1")
    one_thread = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dims)
    assert one_thread is not None

    monkeypatch.delenv("MOLEVIA_GTO_THREADS", raising=False)
    default_threads = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dims)
    assert default_threads is not None
    assert np.array_equal(one_thread, default_threads)

    matrix = np.asarray(
        [[0.9, 0.05, -0.02], [0.05, 0.6, 0.03], [-0.02, 0.03, 0.4]],
        dtype=np.float64,
    )
    monkeypatch.setenv("MOLEVIA_GTO_THREADS", "1")
    q_one_thread = evaluate_quadratic_grid_values_native(basis, matrix, origin, axes, dims)
    monkeypatch.delenv("MOLEVIA_GTO_THREADS", raising=False)
    q_default_threads = evaluate_quadratic_grid_values_native(basis, matrix, origin, axes, dims)
    assert q_one_thread is not None
    assert q_default_threads is not None
    assert np.array_equal(q_one_thread, q_default_threads)


def test_setup_keeps_openmp_optional() -> None:
    setup_source = (ROOT / "setup.py").read_text(encoding="utf-8")
    assert "OptionalOpenMPBuildExt" in setup_source
    assert "MOLEVIA_DISABLE_OPENMP_BUILD" in setup_source
    assert "-fopenmp" in setup_source
    assert "/openmp" in setup_source
