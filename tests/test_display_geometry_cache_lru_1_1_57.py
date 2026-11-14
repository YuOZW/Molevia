from __future__ import annotations

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.settings import DisplayGeometryCache, DisplayGeometryCacheKey


def _key(source: str, mode: str) -> DisplayGeometryCacheKey:
    return DisplayGeometryCacheKey(
        source_structure_id=source,
        structure_revision=0,
        crystal_display_mode=mode,
        packing_range=((0, 1), (0, 1), (0, 1)),
        raw_asu_symmetry=False,
        molecule_preserving_packing=True,
    )


def _molecule(name: str, atom_count: int = 1) -> Molecule:
    atoms = [Atom("C", float(i), 0.0, 0.0) for i in range(atom_count)]
    bonds = [Bond(i, i + 1, 1) for i in range(max(0, atom_count - 1))]
    return Molecule(name=name, path="", atoms=atoms, bonds=bonds, metadata={"crystal_instances": list(range(atom_count))})


def test_display_geometry_cache_evicts_lru_by_total_entry_limit() -> None:
    cache = DisplayGeometryCache(max_entries=2, max_entries_per_source=None, max_estimated_bytes=None)
    k1 = _key("source-a", "packing_1x1x1")
    k2 = _key("source-a", "packing_2x2x2")
    k3 = _key("source-a", "packing_3x3x3")

    cache.put(k1, _molecule("m1"))
    cache.put(k2, _molecule("m2"))
    assert cache.get(k1) is not None  # make k2 the least recently used entry
    cache.put(k3, _molecule("m3"))

    assert len(cache) == 2
    assert cache.get(k1) is not None
    assert cache.get(k2) is None
    assert cache.get(k3) is not None
    assert cache.evictions == 1


def test_display_geometry_cache_evicts_old_entries_per_source() -> None:
    cache = DisplayGeometryCache(max_entries=None, max_entries_per_source=2, max_estimated_bytes=None)
    k1 = _key("source-a", "packing_1x1x1")
    k2 = _key("source-a", "packing_2x2x2")
    k3 = _key("source-a", "packing_3x3x3")
    k_other = _key("source-b", "packing_1x1x1")

    cache.put(k1, _molecule("m1"))
    cache.put(k2, _molecule("m2"))
    cache.put(k_other, _molecule("other"))
    cache.put(k3, _molecule("m3"))

    assert cache.get(k1) is None
    assert cache.get(k2) is not None
    assert cache.get(k3) is not None
    assert cache.get(k_other) is not None
    assert len(cache) == 3


def test_display_geometry_cache_evicts_by_estimated_memory_limit() -> None:
    cache = DisplayGeometryCache(max_entries=None, max_entries_per_source=None, max_estimated_bytes=3200)
    keys = [_key("source-a", f"mode-{i}") for i in range(3)]

    for i, key in enumerate(keys):
        cache.put(key, _molecule(f"m{i}", atom_count=1))

    assert len(cache) == 2
    assert cache.estimated_bytes <= 3200
    assert cache.get(keys[0]) is None
    assert cache.get(keys[1]) is not None
    assert cache.get(keys[2]) is not None


def test_display_geometry_cache_diagnostics_reports_limits_and_counters() -> None:
    cache = DisplayGeometryCache(max_entries=2, max_entries_per_source=1, max_estimated_bytes=4096)
    k1 = _key("source-a", "packing_1x1x1")
    k2 = _key("source-a", "packing_2x2x2")

    cache.put(k1, _molecule("m1"))
    assert cache.get(k1) is not None
    cache.put(k2, _molecule("m2"))
    assert cache.get(k1) is None

    diagnostics = cache.diagnostics()
    text = cache.diagnostics_text()

    assert diagnostics.entries == 1
    assert diagnostics.max_entries == 2
    assert diagnostics.max_entries_per_source == 1
    assert diagnostics.max_estimated_bytes == 4096
    assert diagnostics.hits >= 1
    assert diagnostics.misses >= 1
    assert diagnostics.evictions >= 1
    assert "DisplayGeometry cache" in text
    assert "evictions=" in text
