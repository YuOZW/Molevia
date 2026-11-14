from __future__ import annotations

from collections import deque
from typing import Any, Sequence

from molecule_editor.core.models import Bond, Molecule


def _safe_int(value: Any) -> int | None:
    try:
        return int(value)
    except Exception:
        return None


def component_indices_for_atom(
    molecule: Molecule | None,
    atom_index: int,
    *,
    component_metadata_key: str = "crystal_component_ids",
) -> list[int]:
    """Return the visible connected component containing ``atom_index``.

    This helper is intentionally display-local.  It never expands periodic
    images or tries to complete a crystallographic molecule; it only uses atoms
    and bonds already present in the supplied :class:`Molecule` instance.  That
    makes it suitable for view-level gestures such as double-click selection:

    * ordinary molecules use the current covalent bond graph;
    * multi-part structures return only the clicked part;
    * CIF/PBC views may provide precomputed component ids and still only select
      atoms currently present in the displayed molecule.
    """
    if molecule is None:
        return []
    n_atoms = len(molecule.atoms)
    start = _safe_int(atom_index)
    if start is None or not (0 <= start < n_atoms):
        return []

    metadata_ids = molecule.metadata.get(component_metadata_key) if hasattr(molecule, "metadata") else None
    if isinstance(metadata_ids, (list, tuple)) and len(metadata_ids) == n_atoms:
        cid = _safe_int(metadata_ids[start])
        if cid is not None:
            indices: list[int] = []
            for i, raw in enumerate(metadata_ids):
                value = _safe_int(raw)
                if value == cid:
                    indices.append(i)
            if indices:
                return indices

    return bond_graph_component_indices(n_atoms, molecule.bonds, start)


def bond_graph_component_indices(n_atoms: int, bonds: Sequence[Bond], atom_index: int) -> list[int]:
    """Return the connected component in a visible bond graph."""
    try:
        n = int(n_atoms)
        start = int(atom_index)
    except Exception:
        return []
    if n <= 0 or not (0 <= start < n):
        return []

    adjacency: list[list[int]] = [[] for _ in range(n)]
    for bond in bonds:
        i = _safe_int(getattr(bond, "i", None))
        j = _safe_int(getattr(bond, "j", None))
        if i is None or j is None:
            continue
        if 0 <= i < n and 0 <= j < n and i != j:
            adjacency[i].append(j)
            adjacency[j].append(i)

    visited = {start}
    queue: deque[int] = deque([start])
    while queue:
        i = queue.popleft()
        for j in adjacency[i]:
            if j not in visited:
                visited.add(j)
                queue.append(j)
    return sorted(visited)
