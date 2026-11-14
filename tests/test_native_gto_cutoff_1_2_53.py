from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from molecule_editor.core.gto_basis import ContractedGaussian, GTOBasis, PrimitiveGaussian
from molecule_editor.native import native_module
from molecule_editor.native.gto import (
    evaluate_mo_grid_values_native,
    gto_cutoff_info,
)

ROOT = Path(__file__).resolve().parents[1]


def _native_or_skip():
    native = native_module()
    if native is None:
        pytest.skip("Molevia native extension is not built in this environment")
    return native


def _basis(*, diffuse: bool = False) -> GTOBasis:
    exponents = (0.006, 0.022, 0.18) if diffuse else (0.18, 0.55, 1.6)
    coeffs = (0.42, -0.16, 0.07)
    functions: list[ContractedGaussian] = []
    for idx, (lx, ly, lz) in enumerate(((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1))):
        functions.append(
            ContractedGaussian(
                center_bohr=(0.0, 0.0, 0.0),
                atom_index=0,
                shell_index=0 if idx == 0 else 1,
                function_index=idx,
                label=f"f{idx}",
                angular_terms=((1.0, lx, ly, lz),),
                primitives=tuple(PrimitiveGaussian(a, c) for a, c in zip(exponents, coeffs)),
                shell_type=0 if idx == 0 else 1,
            )
        )
    return GTOBasis(tuple(functions), n_basis_reported=len(functions))


def _grid_args():
    origin = np.asarray([-8.0, -8.0, -8.0], dtype=np.float64)
    axes = np.diag([0.5, 0.5, 0.5]).astype(np.float64)
    dims = np.asarray([33, 33, 33], dtype=np.int64)
    return origin, axes, dims


def test_native_gto_cutoff_has_conservative_shell_and_primitive_distance_guards() -> None:
    source = (ROOT / "native" / "gto_kernels.cpp").read_text(encoding="utf-8")
    assert "MOLEVIA_DISABLE_GTO_CUTOFF" in source
    assert "MOLEVIA_GTO_CUTOFF_EPS" in source
    assert "primitive_cutoff_r2" in source
    assert "shell_cutoff_r2" in source
    assert "build_mo_cutoff_policy" in source
    assert "r2 > cutoff.shell_cutoff_r2" in source
    assert "r2 > cutoff.primitive_cutoff_r2" in source


def test_native_gto_cutoff_can_be_disabled_for_exact_debug_comparison(monkeypatch: pytest.MonkeyPatch) -> None:
    _native_or_skip()
    basis = _basis()
    coeff = np.asarray([0.75, -0.42, 0.27, -0.19], dtype=np.float64)
    origin, axes, dims = _grid_args()

    monkeypatch.setenv("MOLEVIA_DISABLE_GTO_CUTOFF", "1")
    exact = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dims)
    assert exact is not None

    monkeypatch.delenv("MOLEVIA_DISABLE_GTO_CUTOFF", raising=False)
    monkeypatch.setenv("MOLEVIA_GTO_CUTOFF_EPS", "1e-10")
    cutoff = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dims)
    assert cutoff is not None

    # The policy divides the global error budget across primitive terms, so
    # the pointwise error should remain within the configured absolute budget.
    assert np.max(np.abs(cutoff - exact)) <= 1.05e-10


def test_native_gto_cutoff_keeps_diffuse_tail_conservative(monkeypatch: pytest.MonkeyPatch) -> None:
    _native_or_skip()
    basis = _basis(diffuse=True)
    coeff = np.asarray([0.91, -0.31, 0.22, -0.17], dtype=np.float64)
    origin, axes, dims = _grid_args()

    monkeypatch.setenv("MOLEVIA_DISABLE_GTO_CUTOFF", "1")
    exact = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dims)
    assert exact is not None

    monkeypatch.delenv("MOLEVIA_DISABLE_GTO_CUTOFF", raising=False)
    monkeypatch.setenv("MOLEVIA_GTO_CUTOFF_EPS", "1e-10")
    cutoff = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dims)
    assert cutoff is not None

    assert np.max(np.abs(cutoff - exact)) <= 1.05e-10
    # Diffuse orbitals must not be zeroed aggressively at the edge of the
    # practical display box.
    assert np.count_nonzero(np.abs(cutoff) > 1e-8) > 0



def test_native_gto_cutoff_preserves_signed_isosurface_voxel_topology(monkeypatch: pytest.MonkeyPatch) -> None:
    scipy_ndimage = pytest.importorskip("scipy.ndimage")
    _native_or_skip()
    basis = _basis()
    coeff = np.asarray([0.75, -0.42, 0.27, -0.19], dtype=np.float64)
    origin, axes, dims = _grid_args()

    monkeypatch.setenv("MOLEVIA_DISABLE_GTO_CUTOFF", "1")
    exact = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dims)
    assert exact is not None

    monkeypatch.delenv("MOLEVIA_DISABLE_GTO_CUTOFF", raising=False)
    monkeypatch.setenv("MOLEVIA_GTO_CUTOFF_EPS", "1e-10")
    cutoff = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dims)
    assert cutoff is not None

    exact_grid = exact.reshape(tuple(int(v) for v in dims))
    cutoff_grid = cutoff.reshape(tuple(int(v) for v in dims))
    for isovalue in (1e-5, 1e-4, 1e-3):
        for phase in (1.0, -1.0):
            exact_mask = phase * exact_grid > isovalue
            cutoff_mask = phase * cutoff_grid > isovalue
            assert np.array_equal(cutoff_mask, exact_mask)
            assert scipy_ndimage.label(cutoff_mask)[1] == scipy_ndimage.label(exact_mask)[1]

def test_gto_cutoff_info_reports_default_and_environment_override(monkeypatch: pytest.MonkeyPatch) -> None:
    _native_or_skip()
    monkeypatch.delenv("MOLEVIA_DISABLE_GTO_CUTOFF", raising=False)
    monkeypatch.delenv("MOLEVIA_GTO_CUTOFF_EPS", raising=False)
    info = gto_cutoff_info()
    assert info["enabled"] is True
    assert 0.0 < float(info["epsilon"]) <= 1e-10

    monkeypatch.setenv("MOLEVIA_DISABLE_GTO_CUTOFF", "1")
    disabled = gto_cutoff_info()
    assert disabled["enabled"] is False
