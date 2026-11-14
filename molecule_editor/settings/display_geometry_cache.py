from __future__ import annotations

import copy
from collections import OrderedDict
from dataclasses import dataclass
from typing import Iterable

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.settings.cache_keys import DisplayGeometryCacheKey

DEFAULT_DISPLAY_GEOMETRY_CACHE_MAX_ENTRIES = 64
DEFAULT_DISPLAY_GEOMETRY_CACHE_MAX_ENTRIES_PER_SOURCE = 8
DEFAULT_DISPLAY_GEOMETRY_CACHE_MAX_ESTIMATED_BYTES = 256 * 1024 * 1024


@dataclass(frozen=True)
class DisplayGeometryCacheDiagnostics:
    entries: int
    max_entries: int | None
    max_entries_per_source: int | None
    estimated_bytes: int
    max_estimated_bytes: int | None
    hits: int
    misses: int
    stores: int
    evictions: int

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        if total <= 0:
            return 0.0
        return float(self.hits) / float(total)

    def as_dict(self) -> dict[str, object]:
        return {
            "entries": self.entries,
            "max_entries": self.max_entries,
            "max_entries_per_source": self.max_entries_per_source,
            "estimated_bytes": self.estimated_bytes,
            "max_estimated_bytes": self.max_estimated_bytes,
            "hits": self.hits,
            "misses": self.misses,
            "stores": self.stores,
            "evictions": self.evictions,
            "hit_rate": self.hit_rate,
        }


def _copy_metadata_for_cache(metadata: dict) -> dict:
    copied: dict = {}
    for key, value in metadata.items():
        if key == "crystal_structure":
            copied[key] = value
        elif key == "cube":
            copied[key] = value
        else:
            try:
                copied[key] = copy.deepcopy(value)
            except Exception:
                copied[key] = value
    return copied


def clone_molecule_geometry(molecule: Molecule) -> Molecule:
    """Clone a displayed molecule for runtime geometry cache use.

    The expensive immutable source crystal object is intentionally shared by
    reference, while mutable atoms, bonds, and ordinary metadata are copied so
    cached entries are not modified by later UI/state updates.
    """

    return Molecule(
        name=str(molecule.name),
        path=str(molecule.path),
        atoms=[Atom(atom.symbol, atom.x, atom.y, atom.z, atom.charge) for atom in molecule.atoms],
        bonds=[Bond(bond.i, bond.j, bond.order) for bond in molecule.bonds],
        cube=molecule.cube,
        source_format=str(molecule.source_format),
        comment=str(molecule.comment),
        read_only=bool(molecule.read_only),
        metadata=_copy_metadata_for_cache(molecule.metadata if isinstance(molecule.metadata, dict) else {}),
        modified=bool(molecule.modified),
    )


def molecule_bounds(molecule: Molecule) -> tuple[float, float, float, float, float, float] | None:
    if not molecule.atoms:
        return None
    xs = [float(atom.x) for atom in molecule.atoms]
    ys = [float(atom.y) for atom in molecule.atoms]
    zs = [float(atom.z) for atom in molecule.atoms]
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def estimate_molecule_geometry_bytes(molecule: Molecule) -> int:
    """Return a conservative runtime-memory estimate for cached display geometry.

    The value is intentionally approximate.  It is used only for cache eviction
    decisions and diagnostics, not for correctness.  VTK actors are not cached,
    so the estimate covers copied atom/bond objects and lightweight metadata.
    """

    atom_count = len(molecule.atoms)
    bond_count = len(molecule.bonds)
    metadata = molecule.metadata if isinstance(molecule.metadata, dict) else {}
    metadata_overhead = 1024 + 96 * len(metadata)
    crystal_instances = metadata.get("crystal_instances")
    if isinstance(crystal_instances, (list, tuple)):
        metadata_overhead += 160 * len(crystal_instances)
    return int(256 * atom_count + 96 * bond_count + metadata_overhead)


@dataclass
class DisplayGeometry:
    key: DisplayGeometryCacheKey
    molecule: Molecule
    bounds: tuple[float, float, float, float, float, float] | None
    atom_count: int
    bond_count: int
    estimated_bytes: int

    @classmethod
    def from_molecule(cls, key: DisplayGeometryCacheKey, molecule: Molecule) -> "DisplayGeometry":
        return cls(
            key=key,
            molecule=clone_molecule_geometry(molecule),
            bounds=molecule_bounds(molecule),
            atom_count=len(molecule.atoms),
            bond_count=len(molecule.bonds),
            estimated_bytes=estimate_molecule_geometry_bytes(molecule),
        )

    def clone_molecule(self) -> Molecule:
        return clone_molecule_geometry(self.molecule)


class DisplayGeometryCache:
    """Runtime LRU cache for crystal display geometries.

    This cache stores display Molecule geometry only.  It deliberately does not
    store VTK actors/mappers, so hidden structures do not keep renderer state.
    Eviction is based on three independent limits: total entries, entries per
    source crystal, and an approximate memory budget.
    """

    def __init__(
        self,
        *,
        max_entries: int | None = DEFAULT_DISPLAY_GEOMETRY_CACHE_MAX_ENTRIES,
        max_entries_per_source: int | None = DEFAULT_DISPLAY_GEOMETRY_CACHE_MAX_ENTRIES_PER_SOURCE,
        max_estimated_bytes: int | None = DEFAULT_DISPLAY_GEOMETRY_CACHE_MAX_ESTIMATED_BYTES,
    ) -> None:
        self.max_entries = self._normalize_limit(max_entries)
        self.max_entries_per_source = self._normalize_limit(max_entries_per_source)
        self.max_estimated_bytes = self._normalize_limit(max_estimated_bytes)
        self._items: OrderedDict[DisplayGeometryCacheKey, DisplayGeometry] = OrderedDict()
        self.hits = 0
        self.misses = 0
        self.stores = 0
        self.evictions = 0
        self.estimated_bytes = 0

    @staticmethod
    def _normalize_limit(value: int | None) -> int | None:
        if value is None:
            return None
        try:
            limit = int(value)
        except Exception:
            return None
        if limit <= 0:
            return None
        return limit

    def configure(
        self,
        *,
        max_entries: int | None | object = ...,  # type: ignore[assignment]
        max_entries_per_source: int | None | object = ...,  # type: ignore[assignment]
        max_estimated_bytes: int | None | object = ...,  # type: ignore[assignment]
    ) -> None:
        """Update cache limits and evict entries immediately if needed."""

        if max_entries is not ...:
            self.max_entries = self._normalize_limit(max_entries)  # type: ignore[arg-type]
        if max_entries_per_source is not ...:
            self.max_entries_per_source = self._normalize_limit(max_entries_per_source)  # type: ignore[arg-type]
        if max_estimated_bytes is not ...:
            self.max_estimated_bytes = self._normalize_limit(max_estimated_bytes)  # type: ignore[arg-type]
        self._enforce_limits()

    def get(self, key: DisplayGeometryCacheKey) -> DisplayGeometry | None:
        item = self._items.get(key)
        if item is None:
            self.misses += 1
            return None
        self._items.move_to_end(key)
        self.hits += 1
        return item

    def put(self, key: DisplayGeometryCacheKey, molecule: Molecule) -> DisplayGeometry:
        item = DisplayGeometry.from_molecule(key, molecule)
        old = self._items.pop(key, None)
        if old is not None:
            self.estimated_bytes -= int(old.estimated_bytes)
        self._items[key] = item
        self.estimated_bytes += int(item.estimated_bytes)
        self.stores += 1
        self._enforce_limits(protected_key=key)
        return item

    def clear(self) -> None:
        self._items.clear()
        self.estimated_bytes = 0

    def clear_for_source(self, source_structure_id: str) -> None:
        source = str(source_structure_id)
        for key in [key for key in self._items if key.source_structure_id == source]:
            self._remove_key(key, count_eviction=False)

    def diagnostics(self) -> DisplayGeometryCacheDiagnostics:
        return DisplayGeometryCacheDiagnostics(
            entries=len(self._items),
            max_entries=self.max_entries,
            max_entries_per_source=self.max_entries_per_source,
            estimated_bytes=int(self.estimated_bytes),
            max_estimated_bytes=self.max_estimated_bytes,
            hits=int(self.hits),
            misses=int(self.misses),
            stores=int(self.stores),
            evictions=int(self.evictions),
        )

    def diagnostics_text(self) -> str:
        diag = self.diagnostics()
        max_bytes = "unlimited" if diag.max_estimated_bytes is None else f"{diag.max_estimated_bytes / (1024 * 1024):.1f} MiB"
        max_entries = "unlimited" if diag.max_entries is None else str(diag.max_entries)
        max_per_source = "unlimited" if diag.max_entries_per_source is None else str(diag.max_entries_per_source)
        return (
            f"DisplayGeometry cache: entries={diag.entries}/{max_entries}, "
            f"per_source={max_per_source}, estimated={diag.estimated_bytes / (1024 * 1024):.2f} MiB/{max_bytes}, "
            f"hits={diag.hits}, misses={diag.misses}, stores={diag.stores}, "
            f"evictions={diag.evictions}, hit_rate={diag.hit_rate:.1%}"
        )

    def _remove_key(self, key: DisplayGeometryCacheKey, *, count_eviction: bool) -> None:
        item = self._items.pop(key, None)
        if item is None:
            return
        self.estimated_bytes -= int(item.estimated_bytes)
        if self.estimated_bytes < 0:
            self.estimated_bytes = 0
        if count_eviction:
            self.evictions += 1

    def _enforce_limits(self, *, protected_key: DisplayGeometryCacheKey | None = None) -> None:
        if self.max_entries_per_source is not None:
            self._evict_per_source(protected_key=protected_key)
        if self.max_entries is not None:
            while len(self._items) > self.max_entries:
                if not self._evict_one_lru(protected_key=protected_key):
                    break
        if self.max_estimated_bytes is not None:
            while self.estimated_bytes > self.max_estimated_bytes and len(self._items) > 1:
                if not self._evict_one_lru(protected_key=protected_key):
                    break

    def _evict_per_source(self, *, protected_key: DisplayGeometryCacheKey | None) -> None:
        assert self.max_entries_per_source is not None
        counts: dict[str, int] = {}
        # Iterate newest -> oldest so the oldest entries beyond the limit are removed.
        for key in list(reversed(self._items)):
            source = key.source_structure_id
            counts[source] = counts.get(source, 0) + 1
            if counts[source] > self.max_entries_per_source and key != protected_key:
                self._remove_key(key, count_eviction=True)
        # If the protected key is the only over-limit candidate, keep it.  The
        # next insertion/access will evict older entries from that source.

    def _evict_one_lru(self, *, protected_key: DisplayGeometryCacheKey | None) -> bool:
        for key in list(self._items.keys()):
            if key == protected_key and len(self._items) > 1:
                continue
            if key == protected_key and len(self._items) <= 1:
                return False
            self._remove_key(key, count_eviction=True)
            return True
        return False

    def __len__(self) -> int:
        return len(self._items)

    def keys(self) -> Iterable[DisplayGeometryCacheKey]:
        return tuple(self._items.keys())
