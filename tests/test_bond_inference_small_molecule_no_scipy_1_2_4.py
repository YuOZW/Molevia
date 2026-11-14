from __future__ import annotations

import json
import subprocess
import sys

import pytest

from molecule_editor.core.bonds import SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT, infer_bonds
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.native import call_stats, reset_call_stats


def _bond_pairs(mol: Molecule) -> list[tuple[int, int, int]]:
    return sorted((bond.i, bond.j, bond.order) for bond in mol.bonds)


def test_small_molecule_bond_inference_uses_pairwise_path_without_scipy(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"scipy": False}

    def _fail_if_scipy_path_is_used(mol: Molecule, covalent_radii: list[float]) -> None:
        called["scipy"] = True
        raise AssertionError("small molecule bond inference should not use the SciPy cKDTree path")

    monkeypatch.setattr("molecule_editor.core.bonds._infer_bonds_scipy", _fail_if_scipy_path_is_used)
    mol = Molecule(
        "water",
        "",
        [
            Atom("O", 0.0, 0.0, 0.0),
            Atom("H", 0.96, 0.0, 0.0),
            Atom("H", -0.24, 0.93, 0.0),
        ],
    )

    reset_call_stats()

    infer_bonds(mol)

    assert call_stats()["infer_molecule_bonds"]["python_pairwise"] == 1
    assert called["scipy"] is False
    assert _bond_pairs(mol) == [(0, 1, 1), (0, 2, 1)]


def test_small_molecule_bond_inference_does_not_import_scipy_in_clean_process() -> None:
    code = r'''
import json
import sys
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.bonds import infer_bonds
mol = Molecule("water", "", [Atom("O", 0, 0, 0), Atom("H", 0.96, 0, 0), Atom("H", -0.24, 0.93, 0)])
infer_bonds(mol)
print(json.dumps({
    "bonds": sorted((bond.i, bond.j, bond.order) for bond in mol.bonds),
    "scipy_loaded": any(name == "scipy" or name.startswith("scipy.") for name in sys.modules),
}))
'''
    result = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    payload = json.loads(result.stdout)
    assert payload["bonds"] == [[0, 1, 1], [0, 2, 1]]
    assert payload["scipy_loaded"] is False


def test_large_molecule_still_dispatches_to_spatial_index_path(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def _fake_scipy_path(mol: Molecule, covalent_radii: list[float]) -> None:
        captured["atom_count"] = len(mol.atoms)
        captured["radii_count"] = len(covalent_radii)
        mol.bonds = [Bond(0, 1, 1)]

    monkeypatch.setattr("molecule_editor.core.bonds.infer_molecule_bonds_native", lambda *args, **kwargs: None)
    monkeypatch.setattr("molecule_editor.core.bonds._infer_bonds_scipy", _fake_scipy_path)
    atoms = [Atom("C", float(index) * 10.0, 0.0, 0.0) for index in range(SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT + 1)]
    mol = Molecule("large", "", atoms)

    infer_bonds(mol)

    assert captured == {"atom_count": SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT + 1, "radii_count": SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT + 1}
    assert _bond_pairs(mol) == [(0, 1, 1)]
