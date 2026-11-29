from __future__ import annotations

from typing import Any, Dict, List, Sequence

from molecule_editor.core.models import Bond, Molecule
from molecule_editor.crystal.seed_anchor import normalized_shift

CellRanges = tuple[tuple[int, int], tuple[int, int], tuple[int, int]]


def ranges_for_cell_shift(shift: tuple[int, int, int]) -> CellRanges:
    a, b, c = (int(shift[0]), int(shift[1]), int(shift[2]))
    return ((a, a + 1), (b, b + 1), (c, c + 1))


def seed_display_ranges(seed_records: Sequence[Dict[str, Any]]) -> CellRanges:
    if not seed_records:
        return ((0, 1), (0, 1), (0, 1))
    return ranges_for_cell_shift(normalized_shift(seed_records[0].get("display_cell_shift", seed_records[0].get("cell_shift"))))


def source_display_ranges(source: Molecule, seed_records: Sequence[Dict[str, Any]]) -> CellRanges:
    mode = str(source.metadata.get("crystal_display_mode") or "")
    if mode in {"unit_cell", "asymmetric", "complete_asymmetric_molecules", "asu_symmetry"}:
        return seed_display_ranges(seed_records)
    ranges = source.metadata.get("crystal_cell_ranges")
    try:
        (a0, a1), (b0, b1), (c0, c1) = ranges  # type: ignore[misc]
        return ((int(a0), int(a1)), (int(b0), int(b1)), (int(c0), int(c1)))
    except Exception:
        return seed_display_ranges(seed_records)


def subset_bonds(bonds: Sequence[Bond], indices: Sequence[int]) -> List[Bond]:
    mapping = {int(old): int(new) for new, old in enumerate(indices)}
    out: List[Bond] = []
    for bond in bonds:
        if int(bond.i) in mapping and int(bond.j) in mapping:
            out.append(Bond(mapping[int(bond.i)], mapping[int(bond.j)], int(getattr(bond, "order", 1) or 1), provenance=bond.provenance))
    return out


def component_index_map(component_ids: Sequence[int]) -> dict[int, List[int]]:
    out: dict[int, List[int]] = {}
    for i, cid in enumerate(component_ids):
        out.setdefault(int(cid), []).append(int(i))
    return out
