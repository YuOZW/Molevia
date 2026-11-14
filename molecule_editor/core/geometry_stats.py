from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from molecule_editor.core.models import Molecule
from molecule_editor.core.startup_trace import startup_span
from molecule_editor.utils.lazy_numpy import np

_REVISION_ATTR = "_molevia_geometry_revision"
_CACHE_ATTR = "_molevia_geometry_stats_cache"


@dataclass
class MoleculeGeometryStats:
    revision: int
    atom_list_id: int
    bond_list_id: int
    atom_count: int
    bond_count: int
    positions: object
    symbols: tuple[str, ...]
    geometric_center: object
    bounds_min: object
    bounds_max: object
    max_center_distance: float
    _radii_cache: dict[str, object] = field(default_factory=dict, repr=False)
    _array_cache: dict[str, object] = field(default_factory=dict, repr=False)

    def radii_for(self, key: str, radius_func: Callable[[str], float]) -> object:
        cached = self._radii_cache.get(str(key))
        if cached is not None:
            return cached
        unique = {symbol: float(radius_func(symbol)) for symbol in set(self.symbols)}
        values = np.fromiter((unique[symbol] for symbol in self.symbols), dtype=np.float64, count=len(self.symbols))
        self._radii_cache[str(key)] = values
        return values

    def array_for(self, key: str, value_func: Callable[[str], object], *, dtype: object) -> object:
        cached = self._array_cache.get(str(key))
        if cached is not None:
            return cached
        unique = {symbol: value_func(symbol) for symbol in set(self.symbols)}
        values = np.asarray([unique[symbol] for symbol in self.symbols], dtype=dtype)
        self._array_cache[str(key)] = values
        return values

    def weighted_center_for(self, key: str, radius_func: Callable[[str], float]) -> object:
        radii = np.asarray(self.radii_for(key, radius_func), dtype=np.float64)
        weights = np.maximum(radii, 1.0e-6)
        return np.average(np.asarray(self.positions, dtype=np.float64), axis=0, weights=weights)

    def scene_radius_for(self, key: str, radius_func: Callable[[str], float]) -> float:
        radii = np.asarray(self.radii_for(key, radius_func), dtype=np.float64)
        max_atom_radius = float(np.max(radii)) if radii.size else 0.0
        return max(float(self.max_center_distance) + max_atom_radius, 0.5)


def geometry_revision(mol: Molecule) -> int:
    return int(getattr(mol, _REVISION_ATTR, 0) or 0)


def mark_molecule_geometry_changed(mol: Molecule) -> int:
    revision = geometry_revision(mol) + 1
    setattr(mol, _REVISION_ATTR, revision)
    if hasattr(mol, _CACHE_ATTR):
        try:
            delattr(mol, _CACHE_ATTR)
        except Exception:
            setattr(mol, _CACHE_ATTR, None)
    return revision


def _cache_valid(mol: Molecule, cached: object) -> bool:
    return bool(
        isinstance(cached, MoleculeGeometryStats)
        and cached.revision == geometry_revision(mol)
        and cached.atom_list_id == id(getattr(mol, "atoms", None))
        and cached.bond_list_id == id(getattr(mol, "bonds", None))
        and cached.atom_count == len(getattr(mol, "atoms", ()) or ())
        and cached.bond_count == len(getattr(mol, "bonds", ()) or ())
    )


def get_molecule_geometry_stats(mol: Molecule) -> MoleculeGeometryStats:
    cached = getattr(mol, _CACHE_ATTR, None)
    if _cache_valid(mol, cached):
        return cached
    atoms = getattr(mol, "atoms", ()) or ()
    with startup_span(
        "molecule_geometry_stats.build",
        atom_count=len(atoms),
        bond_count=len(getattr(mol, "bonds", ()) or ()),
    ):
        if atoms:
            positions = np.asarray([(float(a.x), float(a.y), float(a.z)) for a in atoms], dtype=np.float64)
            center = positions.mean(axis=0)
            bounds_min = positions.min(axis=0)
            bounds_max = positions.max(axis=0)
            max_center_distance = float(np.max(np.linalg.norm(positions - center[None, :], axis=1)))
        else:
            positions = np.empty((0, 3), dtype=np.float64)
            center = np.zeros(3, dtype=np.float64)
            bounds_min = np.zeros(3, dtype=np.float64)
            bounds_max = np.zeros(3, dtype=np.float64)
            max_center_distance = 0.0
    stats = MoleculeGeometryStats(
        revision=geometry_revision(mol),
        atom_list_id=id(getattr(mol, "atoms", None)),
        bond_list_id=id(getattr(mol, "bonds", None)),
        atom_count=len(atoms),
        bond_count=len(getattr(mol, "bonds", ()) or ()),
        positions=positions,
        symbols=tuple(str(a.symbol) for a in atoms),
        geometric_center=center,
        bounds_min=bounds_min,
        bounds_max=bounds_max,
        max_center_distance=max_center_distance,
    )
    setattr(mol, _CACHE_ATTR, stats)
    return stats


__all__ = [
    "MoleculeGeometryStats",
    "geometry_revision",
    "get_molecule_geometry_stats",
    "mark_molecule_geometry_changed",
]
