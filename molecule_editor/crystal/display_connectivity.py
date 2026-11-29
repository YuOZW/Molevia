from __future__ import annotations

from collections import deque
from itertools import product
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from molecule_editor.config.elements import ELEMENT_CONFIG
from molecule_editor.core.models import Bond
from molecule_editor.core.parser_progress import check_parser_cancelled
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalStructure
from molecule_editor.crystal.spacegroup_symmetry import resolve_cif_symmetry_reference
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


def _local_disorder_assembly(instance: CrystalAtomInstance) -> tuple | None:
    assembly = instance.disorder_assembly
    if not assembly or assembly in {".", "?"}:
        return None
    shift = instance.disorder_assembly_shift
    return assembly, instance.symop_index, tuple(instance.cell_shift if shift is None else shift)


def _exclusive_disorder_group(instance: CrystalAtomInstance) -> str | None:
    group = instance.disorder_group
    return group if group and group not in {"0", ".", "?"} else None


def _same_disorder_exclusion(a: CrystalAtomInstance, b: CrystalAtomInstance, *, translation: Sequence[int] = (0, 0, 0)) -> bool:
    assembly = _local_disorder_assembly(a)
    other_assembly = _local_disorder_assembly(b)
    if other_assembly is not None:
        name, operation, shift = other_assembly
        other_assembly = name, operation, tuple(int(x + y) for x, y in zip(shift, translation))
    first_group, second_group = _exclusive_disorder_group(a), _exclusive_disorder_group(b)
    return bool(assembly is not None and assembly == other_assembly
                and first_group is not None and second_group is not None and first_group != second_group)


_POSITION_TOLERANCE = 1.0e-7
_POSITION_GRID = 10_000_000
_NEIGHBOR_OFFSETS = tuple(product((-1, 0, 1), repeat=3))


def _position_key(frac: np.ndarray, *, periodic: bool) -> tuple[int, int, int]:
    value = np.asarray(frac, dtype=np.float64)
    if periodic:
        value = value % 1.0
    key = tuple(int(x) for x in np.floor(value * _POSITION_GRID))
    return tuple(x % _POSITION_GRID for x in key) if periodic else key


def _nearby_positions(index: dict, site_index: int, frac: np.ndarray, *, periodic: bool):
    key = _position_key(frac, periodic=periodic)
    for offset in _NEIGHBOR_OFFSETS:
        neighbor = tuple(key[k] + offset[k] for k in range(3))
        if periodic:
            neighbor = tuple(x % _POSITION_GRID for x in neighbor)
        yield from index.get((site_index, neighbor), ())


def _reported_site_position(crystal: CrystalStructure, site_index: int, reference: object) -> np.ndarray | None:
    # Omitted symmetry is the original site. An explicit unknown remains unresolved.
    if reference is None or str(reference).strip() == "":
        return np.asarray(crystal.sites_asym[site_index].frac, dtype=np.float64)
    resolved = resolve_cif_symmetry_reference(crystal, reference)
    if resolved is None:
        return None
    op_index, shift = resolved
    return crystal.symmetry_ops[op_index].apply(crystal.sites_asym[site_index].frac) + shift


def _explicit_geom_bonds(
    instances: Sequence[CrystalAtomInstance],
    crystal: CrystalStructure,
    seen: set[tuple[int, int]],
    options=None,
) -> List[Bond]:
    if not crystal.geom_bonds or not instances:
        return []
    source_by_label: dict[str, list[int]] = {}
    for site_index, site in enumerate(crystal.sites_asym):
        source_by_label.setdefault(str(site.label), []).append(site_index)
    absolute: dict[tuple, list[int]] = {}
    periodic: dict[tuple, list[int]] = {}
    for index, instance in enumerate(instances):
        if options is not None and index % 256 == 0:
            check_parser_cancelled(options, phase="reported_bond_index", path=crystal.path)
        absolute.setdefault((instance.site_index, _position_key(instance.frac, periodic=False)), []).append(index)
        periodic.setdefault((instance.site_index, _position_key(instance.frac, periodic=True)), []).append(index)

    out: List[Bond] = []
    unresolved = []
    for record in crystal.geom_bonds:
        check_parser_cancelled(options, phase="reported_bonds", path=crystal.path)
        sites1 = source_by_label.get(str(record.label1), [])
        sites2 = source_by_label.get(str(record.label2), [])
        first = _reported_site_position(crystal, sites1[0], record.site_symmetry_1) if len(sites1) == 1 else None
        second = _reported_site_position(crystal, sites2[0], record.site_symmetry_2) if len(sites2) == 1 else None
        if first is None or second is None:
            unresolved.append({
                "label1": record.label1, "label2": record.label2,
                "symmetry_1": record.site_symmetry_1, "symmetry_2": record.site_symmetry_2,
                "reason": "unresolved_or_ambiguous_site_or_symmetry",
            })
            continue
        # Apply one common crystal operation to both reported endpoints, then
        # translate the pair into each displayed cell. The spatial indexes avoid
        # searching every target image for every anchor image.
        for operation in crystal.symmetry_ops:
            transformed_first = operation.apply(first)
            transformed_second = operation.apply(second)
            for index, i in enumerate(_nearby_positions(periodic, sites1[0], transformed_first, periodic=True)):
                if options is not None and index % 256 == 0:
                    check_parser_cancelled(options, phase="reported_bond_images", path=crystal.path)
                anchor = instances[i]
                shift = np.rint(anchor.frac - transformed_first)
                if not np.allclose(anchor.frac, transformed_first + shift, atol=_POSITION_TOLERANCE, rtol=0):
                    continue
                target = transformed_second + shift
                for j in _nearby_positions(absolute, sites2[0], target, periodic=False):
                    key = (min(i, j), max(i, j))
                    if i == j or key in seen:
                        continue
                    endpoint = instances[j]
                    if not np.allclose(endpoint.frac, target, atol=_POSITION_TOLERANCE, rtol=0):
                        continue
                    if _same_disorder_exclusion(anchor, endpoint):
                        continue
                    seen.add(key)
                    out.append(Bond(key[0], key[1], max(1, int(record.order or 1)), provenance="cif_reported"))
    crystal.metadata["unresolved_geom_bonds"] = unresolved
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
    options=None,
) -> List[Bond]:
    """Infer display connectivity without importing SciPy on the initial CIF path."""

    n = len(instances)
    path = "" if crystal is None else crystal.path
    check_parser_cancelled(options, phase="display_bonds", path=path)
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
                instances, crystal, seen, options
            )
        )

    native_pairs = infer_covalent_display_bonds_native(
        positions,
        [_radius(inst.element) for inst in instances],
        [inst.element for inst in instances],
        [_local_disorder_assembly(inst) for inst in instances],
        [_exclusive_disorder_group(inst) for inst in instances],
        tuple(seen),
        max_cutoff=max_cutoff,
        min_distance=0.25,
    )
    check_parser_cancelled(options, phase="display_bonds", path=path)
    if native_pairs is not None:
        for i, j in native_pairs:
            key = (min(int(i), int(j)), max(int(i), int(j)))
            if key not in seen:
                seen.add(key)
                bonds.append(Bond(key[0], key[1], 1, provenance="inferred"))
        return bonds

    if not allow_scipy_fallback and n > 2000:
        return bonds

    if allow_scipy_fallback:
        from scipy.spatial import cKDTree

        tree = cKDTree(positions)
        if n > 2000:
            counts = tree.query_ball_point(positions, r=max_cutoff, return_length=True)
            if (int(np.sum(counts)) - n) // 2 > 5_000_000:
                raise ValueError("結合の候補が多すぎます。表示範囲を狭めてから再試行してください。")
        pairs = tree.query_pairs(r=max_cutoff, output_type="ndarray")
    else:
        pairs = ((i, j) for i in range(n - 1) for j in range(i + 1, n))
    for index, (raw_i, raw_j) in enumerate(pairs):
        if options is not None and index % 256 == 0:
            check_parser_cancelled(options, phase="display_bond_pairs", path=path)
        i = int(raw_i)
        j = int(raw_j)
        key = (min(i, j), max(i, j))
        if key in seen or not _accept_radius_pair(i, j, instances, positions):
            continue
        seen.add(key)
        bonds.append(Bond(key[0], key[1], 1, provenance="inferred"))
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
