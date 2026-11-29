from __future__ import annotations

from dataclasses import dataclass, field, replace
from itertools import product
from math import prod
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from molecule_editor.config.constants import MAX_ATOMS
from molecule_editor.core.models import Molecule
from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalStructure
from molecule_editor.crystal.seed_anchor import anchor_seed_records, normalized_shift, seed_indices_from_records
from molecule_editor.native import record_native_call
from molecule_editor.native.contact_growth import grow_component_graph_native

CellRanges = Tuple[Tuple[int, int], Tuple[int, int], Tuple[int, int]]
CellShift = Tuple[int, int, int]


@dataclass(frozen=True)
class CrystalEnvironmentRequest:
    """Inputs for finite crystal-environment generation.

    The request is independent from Qt/VTK and is shared by selected molecular
    environment and contact-grow workflows.  Keeping the image generation here
    prevents each workflow from reimplementing ASU-image search bounds.
    """

    crystal: CrystalStructure
    seed_records: Sequence[Mapping[str, Any]]
    radius: float = 5.0
    max_atoms: int = MAX_ATOMS
    extra_metadata: Dict[str, Any] = field(default_factory=dict)
    options: DocumentLoadOptions | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class CrystalEnvironmentResult:
    """Finite ASU-image environment around anchored crystal seeds."""

    request: CrystalEnvironmentRequest
    seed_records: Tuple[Dict[str, Any], ...]
    instances: Tuple[CrystalAtomInstance, ...]
    cell_ranges: CellRanges
    display_shifts: Tuple[CellShift, ...] = tuple()
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def ranges(self) -> CellRanges:
        return self.cell_ranges


@dataclass(frozen=True)
class ComponentGrowResult:
    """Component-level contact-grow selection in an existing environment."""

    seed_components: Tuple[int, ...]
    included_components: Tuple[int, ...]
    selected_atom_indices: Tuple[int, ...]
    edges: Tuple[Tuple[int, int], ...]


def _ranges_for_instances(instances: Sequence[CrystalAtomInstance]) -> CellRanges:
    if not instances:
        return ((0, 1), (0, 1), (0, 1))
    shifts = np.asarray([inst.cell_shift for inst in instances], dtype=np.int64)
    return tuple((int(shifts[:, axis].min()), int(shifts[:, axis].max()) + 1) for axis in range(3))  # type: ignore[return-value]


def instance_record_from_molecule(source: Molecule, atom_index: int) -> Optional[Dict[str, Any]]:
    """Return a normalized crystal-instance record for a displayed atom."""
    records = source.metadata.get("crystal_instances") or []
    try:
        idx = int(atom_index)
    except Exception:
        return None
    if not (0 <= idx < len(records)):
        return None
    record = dict(records[idx])
    if "cart" not in record and 0 <= idx < len(source.atoms):
        record["cart"] = source.atoms[idx].pos()
    record["cell_shift"] = normalized_shift(record.get("cell_shift"))
    try:
        record["site_index"] = int(record.get("site_index", -1))
    except Exception:
        record["site_index"] = -1
    try:
        record["symop_index"] = int(record.get("symop_index", -1))
    except Exception:
        record["symop_index"] = -1
    return record


def seed_records_from_molecule(source: Molecule, selected_indices: Sequence[int]) -> List[Dict[str, Any]]:
    """Collect normalized crystal seed records from selected displayed atoms."""
    records: List[Dict[str, Any]] = []
    for raw in selected_indices:
        rec = instance_record_from_molecule(source, int(raw)) if _is_int_like(raw) else None
        if rec is not None:
            records.append(rec)
    return records


def _is_int_like(value: Any) -> bool:
    try:
        int(value)
        return True
    except Exception:
        return False


def anchored_seed_records(crystal: CrystalStructure, seed_records: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Anchor user-selected records to the source crystal's canonical images."""
    normalized = [dict(record) for record in seed_records]
    if not normalized:
        return []
    return anchor_seed_records(crystal, normalized)


def seed_cart_positions(seed_records: Sequence[Mapping[str, Any]]) -> np.ndarray:
    """Return finite Cartesian positions from seed records."""
    positions: list[np.ndarray] = []
    for rec in seed_records:
        try:
            arr = np.asarray(rec.get("cart"), dtype=np.float64)
        except Exception:
            continue
        if arr.shape == (3,) and np.isfinite(arr).all():
            positions.append(arr)
    if not positions:
        return np.empty((0, 3), dtype=np.float64)
    return np.asarray(positions, dtype=np.float64)


def _component_translation_ranges(points: np.ndarray, seed_fracs: np.ndarray, reciprocal_bounds: np.ndarray) -> list[range]:
    lower = np.ceil(seed_fracs.min(axis=0) - reciprocal_bounds - points.max(axis=0) - 1e-10)
    upper = np.floor(seed_fracs.max(axis=0) + reciprocal_bounds - points.min(axis=0) + 1e-10)
    return [range(int(start), int(stop) + 1) for start, stop in zip(lower, upper)]


def build_environment_result(request: CrystalEnvironmentRequest) -> CrystalEnvironmentResult:
    """Generate complete molecular components within the seed distance shell.

    Reciprocal vector norms bound fractional translations in skew cells. Actual
    Cartesian distances decide inclusion after completing the source molecules.
    """
    crystal = request.crystal
    options = request.options
    check_parser_cancelled(options, phase="crystal_environment_start", path=crystal.path)
    radius = float(request.radius)
    if not np.isfinite(radius) or radius < 0:
        raise ValueError("周囲表示の半径には0以上の有限な距離を指定してください。")
    if request.max_atoms <= 0:
        raise ValueError("周囲表示の原子数上限には正の値を指定してください。")
    if not request.seed_records:
        return CrystalEnvironmentResult(request, tuple(), tuple(), ((0, 1), (0, 1), (0, 1)), tuple(), dict(request.extra_metadata))

    seeds = anchored_seed_records(request.crystal, request.seed_records)
    if not seeds:
        return CrystalEnvironmentResult(request, tuple(), tuple(), ((0, 1), (0, 1), (0, 1)), tuple(), dict(request.extra_metadata))

    seed_positions = seed_cart_positions(seeds)
    if seed_positions.size == 0:
        return CrystalEnvironmentResult(request, tuple(seeds), tuple(), ((0, 1), (0, 1), (0, 1)), tuple(), dict(request.extra_metadata))

    from scipy.spatial import cKDTree
    from molecule_editor.crystal.display_connectivity import connected_components
    from molecule_editor.crystal.molecular_packing import expand_complete_packing_ranges

    unit, _, unit_bonds, _ = expand_complete_packing_ranges(crystal, ((0, 1),) * 3, options=options)
    component_ids = connected_components(len(unit), unit_bonds)
    components: dict[int, list[CrystalAtomInstance]] = {}
    for instance, component_id in zip(unit, component_ids):
        components.setdefault(component_id, []).append(instance)

    seed_fracs = crystal.cell.cart_to_fractional(seed_positions)
    reciprocal_bounds = radius * np.linalg.norm(crystal.cell.cart_to_frac, axis=0)
    tree = cKDTree(seed_positions)
    instances: list[CrystalAtomInstance] = []
    display_shifts = []
    seen: set[tuple] = set()
    examined = 0
    selected_components = 0
    search_ranges: list[list[range]] = []
    plans = []
    total = 0
    for component in components.values():
        check_parser_cancelled(options, phase="crystal_environment_component", path=crystal.path)
        fracs = np.asarray([instance.frac for instance in component])
        shift_ranges = _component_translation_ranges(fracs, seed_fracs, reciprocal_bounds)
        search_ranges.append(shift_ranges)
        work = prod(len(axis_range) for axis_range in shift_ranges)
        if work * len(component) > int(request.max_atoms) * 8:
            raise ValueError("周囲表示の探索範囲が大きすぎます。表示半径または選択範囲を小さくしてください。")
        total += work
        plans.append((component, fracs, shift_ranges))
    report_parser_progress(options, "crystal_environment", total=total, path=crystal.path, parser="crystal")
    for component, fracs, shift_ranges in plans:
        for shift in product(*shift_ranges):
            examined += 1
            if examined % 128 == 0:
                check_parser_cancelled(options, phase="crystal_environment_translate", path=crystal.path)
                report_parser_progress(options, "crystal_environment", current=examined, total=total,
                                       path=crystal.path, parser="crystal", atom_count=len(instances))
            translated = fracs + shift
            positions = crystal.cell.frac_to_cartesian(translated)
            distances, _ = tree.query(positions, k=1)
            if float(np.min(distances)) > radius + 1e-9:
                continue
            selected_components += 1
            for index, instance in enumerate(component):
                key = (instance.site_index, tuple(np.round(translated[index], 8)))
                if key in seen:
                    continue
                if len(instances) >= int(request.max_atoms):
                    raise ValueError(f"周囲表示が上限の {int(request.max_atoms):,} 原子を超えます。表示半径を小さくしてください。")
                seen.add(key)
                instances.append(replace(instance, frac=translated[index], cart=positions[index],
                                         cell_shift=tuple(int(a + b) for a, b in zip(instance.cell_shift, shift)),
                                         disorder_assembly_shift=tuple(int(a + b) for a, b in zip(instance.disorder_assembly_shift or instance.cell_shift, shift))))
                display_shifts.append(tuple(int(value) for value in shift))
    check_parser_cancelled(options, phase="crystal_environment_done", path=crystal.path)
    center_shift = normalized_shift(seeds[0].get("anchor_cell_shift", seeds[0].get("cell_shift")))
    ranges = tuple((min(parts[axis].start for parts in search_ranges), max(parts[axis].stop for parts in search_ranges)) for axis in range(3)) if search_ranges else ((0, 1),) * 3
    padding = max(1, *(max(abs(low - center_shift[axis]), abs(high - 1 - center_shift[axis])) for axis, (low, high) in enumerate(ranges)))
    metadata = dict(request.extra_metadata)
    metadata.update(
        {
            "crystal_environment_radius": float(request.radius),
            "crystal_selected_seed_records": seeds,
            "crystal_environment_padding": int(padding),
            "crystal_environment_image_count": selected_components,
            "crystal_environment_search_ranges": ranges,
        }
    )
    if crystal.metadata.get("packing_completion_warning"):
        metadata["crystal_environment_warning"] = crystal.metadata["packing_completion_warning"]
    return CrystalEnvironmentResult(
        request=request,
        seed_records=tuple(dict(seed) for seed in seeds),
        instances=tuple(instances),
        cell_ranges=_ranges_for_instances(instances),
        display_shifts=tuple(tuple(int(x) for x in shift) for shift in display_shifts),
        metadata=metadata,
    )


def build_environment_from_molecule(
    source: Molecule,
    selected_indices: Sequence[int],
    *,
    radius: float,
    max_atoms: int = MAX_ATOMS,
    extra_metadata: Optional[Dict[str, Any]] = None,
    options: DocumentLoadOptions | None = None,
) -> CrystalEnvironmentResult:
    """Build an environment around selected atoms from a displayed crystal molecule."""
    crystal = source.metadata.get("crystal_structure")
    if not isinstance(crystal, CrystalStructure):
        raise ValueError("現在の構造にはCrystalStructure情報がありません。")
    seed_records = seed_records_from_molecule(source, selected_indices)
    return build_environment_result(
        CrystalEnvironmentRequest(
            crystal=crystal,
            seed_records=seed_records,
            radius=float(radius),
            max_atoms=int(max_atoms),
            extra_metadata=dict(extra_metadata or {}),
            options=options,
        )
    )


def _interaction_atom_indices(item: Mapping[str, Any]) -> list[int]:
    atom_ids: list[int] = []
    atoms = item.get("atoms") or item.get("line") or ()
    if isinstance(atoms, (list, tuple)):
        for value in atoms:
            try:
                atom_ids.append(int(value))
            except Exception:
                continue
    if not atom_ids and item.get("rings"):
        try:
            ring0, ring1 = item.get("rings")
            if ring0 and ring1:
                atom_ids.extend([int(ring0[0]), int(ring1[0])])
        except Exception:
            pass
    return atom_ids


def interaction_atom_pairs(component_ids: Sequence[int], interactions: Sequence[Mapping[str, Any]]) -> Tuple[Tuple[int, int], ...]:
    """Return atom-index pairs that define component-level interaction edges."""
    n = len(component_ids)
    pairs: list[tuple[int, int]] = []
    for item in interactions:
        atom_ids = [i for i in _interaction_atom_indices(item) if 0 <= i < n]
        if len(atom_ids) < 2:
            continue
        a0 = int(atom_ids[0])
        for atom_id in atom_ids[1:]:
            pairs.append((a0, int(atom_id)))
    return tuple(pairs)


def interaction_component_edges(component_ids: Sequence[int], interactions: Sequence[Mapping[str, Any]]) -> dict[int, set[int]]:
    """Build a component graph from intermolecular interaction records."""
    comps = [int(c) for c in component_ids]
    graph: dict[int, set[int]] = {}
    for a0, atom_id in interaction_atom_pairs(comps, interactions):
        c0 = comps[int(a0)]
        c1 = comps[int(atom_id)]
        if c0 == c1:
            continue
        graph.setdefault(c0, set()).add(c1)
        graph.setdefault(c1, set()).add(c0)
    return graph


def component_indices_for_components(component_ids: Sequence[int], component_set: Iterable[int]) -> Tuple[int, ...]:
    wanted = {int(c) for c in component_set}
    return tuple(i for i, cid in enumerate(component_ids) if int(cid) in wanted)


def grow_components_by_interactions(
    component_ids: Sequence[int],
    interactions: Sequence[Mapping[str, Any]],
    seed_atom_indices: Sequence[int],
    *,
    generations: int = 1,
) -> ComponentGrowResult:
    """Grow from seed components over the interaction component graph."""
    comps = [int(c) for c in component_ids]
    seed_components = {int(comps[int(i)]) for i in seed_atom_indices if 0 <= int(i) < len(comps)}
    if not seed_components:
        return ComponentGrowResult(tuple(), tuple(), tuple(), tuple())
    pairs = interaction_atom_pairs(comps, interactions)
    native_result = grow_component_graph_native(comps, pairs, seed_atom_indices, generations=int(generations))
    if native_result is not None:
        seed_components_native, include_native, selected_native, edges_native = native_result
        return ComponentGrowResult(
            seed_components=seed_components_native,
            included_components=include_native,
            selected_atom_indices=selected_native,
            edges=edges_native,
        )

    record_native_call("grow_component_graph", "python")
    graph = interaction_component_edges(comps, interactions)
    depth = max(1, int(generations))
    include = set(seed_components)
    frontier = set(seed_components)
    for _ in range(depth):
        next_frontier: set[int] = set()
        for cid in frontier:
            for nb in graph.get(int(cid), set()):
                if nb not in include:
                    include.add(nb)
                    next_frontier.add(nb)
        frontier = next_frontier
        if not frontier:
            break
    edges = tuple(sorted((min(a, b), max(a, b)) for a, nbs in graph.items() for b in nbs if a <= b))
    selected = component_indices_for_components(comps, include)
    return ComponentGrowResult(
        seed_components=tuple(sorted(seed_components)),
        included_components=tuple(sorted(include)),
        selected_atom_indices=selected,
        edges=edges,
    )


def seed_indices_in_instances(instances: Sequence[CrystalAtomInstance], seed_records: Sequence[Mapping[str, Any]]) -> Tuple[int, ...]:
    return tuple(seed_indices_from_records(instances, seed_records))
