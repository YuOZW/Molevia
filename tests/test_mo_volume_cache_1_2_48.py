from __future__ import annotations

import numpy as np

from molecule_editor.core.models import Atom, CubeData, Molecule
from molecule_editor.core.mo_grid_cache import MoGridCache, build_mo_grid_cache_key
from molecule_editor.core.volumetric import VolumeGrid


def _mol(path: str = "calc.fchk") -> Molecule:
    return Molecule(
        name="water",
        path=path,
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.8, 0.0, 0.0)],
        metadata={"fchk": {"basis_revision": 1, "mo_coefficients_revision": 2}},
    )


def _orbital(index: int = 5, spin: str = "Alpha") -> dict:
    return {
        "index": index,
        "spin": spin,
        "coefficient_field": "Alpha MO coefficients",
        "coeff_offset": (index - 1) * 8,
        "coeff_count": 8,
    }


def _cube(label: str) -> CubeData:
    grid = VolumeGrid(
        dimensions=(2, 2, 2),
        origin=(0.0, 0.0, 0.0),
        axes=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        values=np.arange(8, dtype=np.float32),
    )
    return CubeData(path=label, image=None, scalar_range=grid.scalar_range, kind="molecular_orbital", label=label, grid=grid)


def test_mo_grid_cache_reuses_identical_grid_and_ignores_display_only_settings() -> None:
    mol = _mol()
    orbital = _orbital()
    options = {"grid_spacing": 0.35, "padding": 3.0, "max_axis_points": 72}
    key = build_mo_grid_cache_key(mol, orbital, options)
    cache = MoGridCache(max_entries=3)
    cube = _cube("homo")
    cache.put(key, cube)

    assert cache.get(build_mo_grid_cache_key(mol, orbital, {**options, "isovalue": 0.04, "opacity": 0.2})) is cube


def test_mo_grid_cache_key_invalidates_spin_grid_geometry_and_basis_revision() -> None:
    mol = _mol()
    orbital = _orbital()
    options = {"grid_spacing": 0.35, "padding": 3.0, "max_axis_points": 72}
    base = build_mo_grid_cache_key(mol, orbital, options)

    assert build_mo_grid_cache_key(mol, _orbital(spin="Beta"), options) != base
    assert build_mo_grid_cache_key(mol, orbital, {**options, "grid_spacing": 0.25}) != base
    mol.atoms[1].x += 0.1
    moved = build_mo_grid_cache_key(mol, orbital, options)
    assert moved != base
    mol.metadata["fchk"]["basis_revision"] = 2
    assert build_mo_grid_cache_key(mol, orbital, options) != moved


def test_mo_grid_cache_is_bounded_lru() -> None:
    mol = _mol()
    cache = MoGridCache(max_entries=2)
    key1 = build_mo_grid_cache_key(mol, _orbital(1), {})
    key2 = build_mo_grid_cache_key(mol, _orbital(2), {})
    key3 = build_mo_grid_cache_key(mol, _orbital(3), {})
    cache.put(key1, _cube("1"))
    cache.put(key2, _cube("2"))
    assert cache.get(key1) is not None  # key2 becomes oldest
    cache.put(key3, _cube("3"))
    assert cache.get(key2) is None
    assert cache.get(key1) is not None
    assert cache.get(key3) is not None
