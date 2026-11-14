from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from molecule_editor.core.bonds import SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT, infer_bonds
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.native import call_stats, reset_call_stats
from molecule_editor.native.bonds import infer_molecule_bonds_native

ROOT = Path(__file__).resolve().parents[1]


def _bond_pairs(mol: Molecule) -> list[tuple[int, int, int]]:
    return sorted((bond.i, bond.j, bond.order) for bond in mol.bonds)


def _large_linear_atoms() -> list[Atom]:
    atoms = [Atom("C", float(index) * 10.0, 0.0, 0.0) for index in range(SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT + 1)]
    atoms[1].x = 1.4
    return atoms


def test_large_molecule_bond_inference_uses_native_before_scipy(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def _fake_native(positions: object, covalent_radii: list[float], **kwargs: float) -> list[tuple[int, int]]:
        arr = np.asarray(positions)
        captured["shape"] = tuple(arr.shape)
        captured["radii_count"] = len(covalent_radii)
        captured["max_cutoff"] = kwargs["max_cutoff"]
        return [(0, 1)]

    def _fail_scipy(mol: Molecule, covalent_radii: list[float]) -> None:
        raise AssertionError("native large-molecule bond inference should run before SciPy fallback")

    monkeypatch.setattr("molecule_editor.core.bonds.infer_molecule_bonds_native", _fake_native)
    monkeypatch.setattr("molecule_editor.core.bonds._infer_bonds_scipy", _fail_scipy)
    mol = Molecule("large", "", _large_linear_atoms())

    infer_bonds(mol)

    assert captured["shape"] == (SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT + 1, 3)
    assert captured["radii_count"] == SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT + 1
    assert float(captured["max_cutoff"]) > 0.0
    assert _bond_pairs(mol) == [(0, 1, 1)]


def test_large_molecule_bond_inference_falls_back_to_scipy_when_native_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def _missing_native(*args: object, **kwargs: object) -> None:
        return None

    def _fake_scipy_path(mol: Molecule, covalent_radii: list[float]) -> None:
        captured["atom_count"] = len(mol.atoms)
        captured["radii_count"] = len(covalent_radii)
        mol.bonds = [Bond(0, 1, 1)]

    monkeypatch.setattr("molecule_editor.core.bonds.infer_molecule_bonds_native", _missing_native)
    monkeypatch.setattr("molecule_editor.core.bonds._infer_bonds_scipy", _fake_scipy_path)
    mol = Molecule("large", "", _large_linear_atoms())

    infer_bonds(mol)

    assert captured == {"atom_count": SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT + 1, "radii_count": SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT + 1}
    assert _bond_pairs(mol) == [(0, 1, 1)]


def test_native_bond_wrapper_records_fallback_when_kernel_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("molecule_editor.native.bonds.native_module", lambda: SimpleNamespace())
    reset_call_stats()

    result = infer_molecule_bonds_native(
        [[0.0, 0.0, 0.0], [1.4, 0.0, 0.0]],
        [0.76, 0.76],
        max_cutoff=2.0,
        scale=1.25,
        margin=0.10,
        min_distance=0.35,
    )

    assert result is None
    assert call_stats()["infer_molecule_bonds"]["fallback"] == 1


def test_native_bond_wrapper_normalizes_native_result_and_records_native(monkeypatch: pytest.MonkeyPatch) -> None:
    def _kernel(positions: np.ndarray, radii: np.ndarray, max_cutoff: float, scale: float, margin: float, min_distance: float) -> np.ndarray:
        assert positions.dtype == np.float64
        assert radii.dtype == np.float64
        assert positions.shape == (3, 3)
        assert radii.shape == (3,)
        assert max_cutoff == pytest.approx(2.2)
        assert scale == pytest.approx(1.25)
        assert margin == pytest.approx(0.10)
        assert min_distance == pytest.approx(0.35)
        return np.asarray([[0, 1], [1, 2]], dtype=np.int64)

    monkeypatch.setattr("molecule_editor.native.bonds.native_module", lambda: SimpleNamespace(infer_molecule_bonds=_kernel))
    reset_call_stats()

    result = infer_molecule_bonds_native(
        [[0.0, 0.0, 0.0], [1.4, 0.0, 0.0], [3.0, 0.0, 0.0]],
        [0.76, 0.76, 0.76],
        max_cutoff=2.2,
        scale=1.25,
        margin=0.10,
        min_distance=0.35,
    )

    assert result == [(0, 1), (1, 2)]
    assert call_stats()["infer_molecule_bonds"]["native"] == 1


def test_native_bond_kernel_is_registered_in_source_and_build_script() -> None:
    bindings = (ROOT / "native" / "bindings.cpp").read_text(encoding="utf-8")
    header = (ROOT / "native" / "native_common.hpp").read_text(encoding="utf-8")
    setup = (ROOT / "setup.py").read_text(encoding="utf-8")
    native_info = (ROOT / "native" / "native_info.cpp").read_text(encoding="utf-8")

    assert "infer_molecule_bonds" in bindings
    assert "PyObject* infer_molecule_bonds" in header
    assert "native/molecule_bond_kernels.cpp" in setup
    assert "infer_molecule_bonds" in native_info


def test_compiled_native_bond_kernel_matches_pairwise_thresholds_when_available() -> None:
    from molecule_editor.native import native_module

    native = native_module()
    if native is None or not callable(getattr(native, "infer_molecule_bonds", None)):
        pytest.skip("Molevia native extension with infer_molecule_bonds is not built in this environment")
    positions = np.asarray(
        [
            [0.0, 0.0, 0.0],
            [1.4, 0.0, 0.0],
            [3.0, 0.0, 0.0],
            [9.0, 0.0, 0.0],
        ],
        dtype=np.float64,
    )
    radii = np.asarray([0.76, 0.76, 0.76, 0.76], dtype=np.float64)

    pairs = infer_molecule_bonds_native(
        positions,
        radii,
        max_cutoff=2.0,
        scale=1.25,
        margin=0.10,
        min_distance=0.35,
    )

    assert pairs is not None
    assert sorted(pairs) == [(0, 1), (1, 2)]
