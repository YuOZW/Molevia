from __future__ import annotations

from collections import deque
import re
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from molecule_editor.config.elements import ELEMENT_CONFIG
from molecule_editor.core.models import Bond
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalBondRecord, CrystalStructure
from molecule_editor.native.crystal import connected_components_native, infer_covalent_display_bonds_native

_COMPONENT_PALETTE_U8 = np.array(
    [
        (31, 119, 180),
        (255, 127, 14),
        (44, 160, 44),
        (214, 39, 40),
        (148, 103, 189),
        (140, 86, 75),
        (227, 119, 194),
        (127, 127, 127),
        (188, 189, 34),
        (23, 190, 207),
        (66, 135, 245),
        (245, 66, 132),
    ],
    dtype=np.uint8,
)

_FALLBACK_COVALENT_RADII = {
    "H": 0.31,
    "B": 0.85,
    "C": 0.76,
    "N": 0.71,
    "O": 0.66,
    "F": 0.57,
    "Si": 1.11,
    "P": 1.07,
    "S": 1.05,
    "Cl": 1.02,
    "Br": 1.20,
    "I": 1.39,
}


def _radius(symbol: str) -> float:
    try:
        value = float(ELEMENT_CONFIG.covalent_radius(symbol))
        if np.isfinite(value) and value > 0:
            return value
    except Exception:
        pass
    return float(_FALLBACK_COVALENT_RADII.get(symbol, 0.77))


def _identity_symop_index(crystal: CrystalStructure) -> int:
    for i, op in enumerate(crystal.symmetry_ops):
        try:
            rot = np.asarray(op.rotation, dtype=np.float64)
            trans = np.asarray(op.translation, dtype=np.float64)
            if np.allclose(rot, np.eye(3), atol=1.0e-8) and np.allclose(
                trans - np.round(trans), 0.0, atol=1.0e-8
            ):
                return int(i)
        except Exception:
            continue
    return 0


def _same_disorder_exclusion(a: CrystalAtomInstance, b: CrystalAtomInstance) -> bool:
    if a.disorder_assembly and a.disorder_assembly == b.disorder_assembly:
        if a.disorder_group and b.disorder_group and a.disorder_group != b.disorder_group:
            return True
    return False


def _parse_symmetry_suffix_for_display(value: object) -> Optional[tuple[int, tuple[int, int, int]]]:
    s = str(value or "").strip().strip("'\"")
    if not s or s in {".", "?"}:
        return None
    match = re.match(r"^(\d+)\s*_\s*([+-]?\d)([+-]?\d)([+-]?\d)$", s)
    if not match:
        return None
    return max(0, int(match.group(1)) - 1), (
        int(match.group(2)) - 5,
        int(match.group(3)) - 5,
        int(match.group(4)) - 5,
    )


def _candidate_indices_for_geom_label(
    by_label: Dict[str, List[int]],
    instances: Sequence[CrystalAtomInstance],
    label: str,
    symmetry_suffix: Optional[str],
) -> List[int]:
    candidates = by_label.get(str(label), [])
    parsed = _parse_symmetry_suffix_for_display(symmetry_suffix)
    if parsed is None:
        return candidates
    op_idx, _shift = parsed
    return [idx for idx in candidates if int(instances[idx].symop_index) == int(op_idx)]


def _explicit_geom_bonds(
    instances: Sequence[CrystalAtomInstance],
    positions: np.ndarray,
    geom_bonds: Sequence[CrystalBondRecord],
    seen: set[tuple[int, int]],
) -> List[Bond]:
    if not geom_bonds or not instances:
        return []
    by_label: Dict[str, List[int]] = {}
    for idx, inst in enumerate(instances):
        by_label.setdefault(str(inst.label), []).append(int(idx))
    out: List[Bond] = []
    for rec in geom_bonds:
        cand1 = _candidate_indices_for_geom_label(
            by_label, instances, str(rec.label1), rec.site_symmetry_1
        )
        cand2 = _candidate_indices_for_geom_label(
            by_label, instances, str(rec.label2), rec.site_symmetry_2
        )
        if not cand1 or not cand2:
            continue
        sym1 = _parse_symmetry_suffix_for_display(rec.site_symmetry_1)
        sym2 = _parse_symmetry_suffix_for_display(rec.site_symmetry_2)
        relative_shift = None
        if sym1 is not None or sym2 is not None:
            shift1 = sym1[1] if sym1 is not None else (0, 0, 0)
            shift2 = sym2[1] if sym2 is not None else (0, 0, 0)
            relative_shift = tuple(int(shift2[k] - shift1[k]) for k in range(3))
        for i in cand1:
            best_j = -1
            best_distance = float("inf")
            a = instances[i]
            for j in cand2:
                if i == j:
                    continue
                key = (min(i, j), max(i, j))
                if key in seen:
                    continue
                b = instances[j]
                if relative_shift is not None:
                    actual_shift = tuple(
                        int(b.cell_shift[k] - a.cell_shift[k]) for k in range(3)
                    )
                    if actual_shift != relative_shift and actual_shift != (0, 0, 0):
                        continue
                if _same_disorder_exclusion(a, b):
                    continue
                distance = float(np.linalg.norm(positions[i] - positions[j]))
                if distance < 0.20:
                    continue
                if distance < best_distance:
                    best_j = int(j)
                    best_distance = distance
            if best_j < 0:
                continue
            expected = float(rec.distance) if rec.distance is not None and rec.distance > 0 else 0.0
            if expected > 0:
                cutoff = max(expected + 0.30, expected * 1.25)
            else:
                b = instances[best_j]
                cutoff = min(3.0, 1.35 * (_radius(a.element) + _radius(b.element)) + 0.18)
            if best_distance <= cutoff:
                key = (min(i, best_j), max(i, best_j))
                seen.add(key)
                out.append(Bond(key[0], key[1], max(1, int(getattr(rec, "order", 1) or 1))))
    return out


def _accept_radius_pair(
    i: int,
    j: int,
    instances: Sequence[CrystalAtomInstance],
    positions: np.ndarray,
) -> bool:
    a = instances[i]
    b = instances[j]
    if _same_disorder_exclusion(a, b):
        return False
    delta = positions[i] - positions[j]
    distance_sq = float(np.dot(delta, delta))
    if distance_sq < 0.25 * 0.25:
        return False
    scale = 1.16 if "H" in {a.element, b.element} else 1.22
    cutoff = scale * (_radius(a.element) + _radius(b.element)) + 0.08
    return distance_sq <= cutoff * cutoff


def infer_display_bonds(
    instances: Sequence[CrystalAtomInstance],
    crystal: Optional[CrystalStructure] = None,
    *,
    use_geom_bonds: bool = True,
    allow_scipy_fallback: bool = True,
) -> List[Bond]:
    """Infer display connectivity without importing SciPy on the initial CIF path."""

    n = len(instances)
    if n < 2:
        return []
    positions = np.asarray([inst.cart for inst in instances], dtype=np.float64)
    if not np.isfinite(positions).all():
        return []
    max_cutoff = 2.35
    bonds: List[Bond] = []
    seen: set[tuple[int, int]] = set()
    if crystal is not None and use_geom_bonds:
        bonds.extend(
            _explicit_geom_bonds(
                instances, positions, getattr(crystal, "geom_bonds", []) or [], seen
            )
        )

    native_pairs = infer_covalent_display_bonds_native(
        positions,
        [_radius(inst.element) for inst in instances],
        [inst.element for inst in instances],
        [inst.disorder_assembly for inst in instances],
        [inst.disorder_group for inst in instances],
        tuple(seen),
        max_cutoff=max_cutoff,
        min_distance=0.25,
    )
    if native_pairs is not None:
        for i, j in native_pairs:
            key = (min(int(i), int(j)), max(int(i), int(j)))
            if key not in seen:
                seen.add(key)
                bonds.append(Bond(key[0], key[1], 1))
        return bonds

    if n > 2000:
        return bonds

    if allow_scipy_fallback:
        from scipy.spatial import cKDTree

        pairs = cKDTree(positions).query_pairs(r=max_cutoff)
    else:
        pairs = ((i, j) for i in range(n - 1) for j in range(i + 1, n))
    for raw_i, raw_j in pairs:
        i = int(raw_i)
        j = int(raw_j)
        key = (min(i, j), max(i, j))
        if key in seen or not _accept_radius_pair(i, j, instances, positions):
            continue
        seen.add(key)
        bonds.append(Bond(key[0], key[1], 1))
    return bonds


def infer_initial_display_bonds(
    instances: Sequence[CrystalAtomInstance],
    crystal: Optional[CrystalStructure] = None,
) -> List[Bond]:
    return infer_display_bonds(
        instances,
        crystal=crystal,
        use_geom_bonds=True,
        allow_scipy_fallback=False,
    )


def connected_components(n_atoms: int, bonds: Sequence[Bond]) -> List[int]:
    native = connected_components_native(int(n_atoms), bonds)
    if native is not None:
        return native
    adjacency: List[List[int]] = [[] for _ in range(n_atoms)]
    for bond in bonds:
        if 0 <= bond.i < n_atoms and 0 <= bond.j < n_atoms:
            adjacency[bond.i].append(bond.j)
            adjacency[bond.j].append(bond.i)
    components = [-1] * n_atoms
    component_id = 0
    for start in range(n_atoms):
        if components[start] >= 0:
            continue
        components[start] = component_id
        queue: deque[int] = deque([start])
        while queue:
            i = queue.popleft()
            for j in adjacency[i]:
                if components[j] < 0:
                    components[j] = component_id
                    queue.append(j)
        component_id += 1
    return components


def component_colors(
    component_ids: Sequence[int], default_by_element: bool = False
) -> List[Tuple[int, int, int]]:
    del default_by_element
    return [
        tuple(int(x) for x in _COMPONENT_PALETTE_U8[int(cid) % len(_COMPONENT_PALETTE_U8)])
        for cid in component_ids
    ]


__all__ = [
    "_identity_symop_index",
    "_radius",
    "_same_disorder_exclusion",
    "component_colors",
    "connected_components",
    "infer_display_bonds",
    "infer_initial_display_bonds",
]
