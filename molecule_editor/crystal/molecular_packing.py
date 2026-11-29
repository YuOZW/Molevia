from __future__ import annotations

from dataclasses import replace
from itertools import product
from typing import List

import numpy as np

from molecule_editor.config.constants import MAX_ATOMS
from molecule_editor.core.models import Bond
from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalStructure
from molecule_editor.crystal.symmetry_images import flatten_images, generate_asu_images, ranges_for_packing_mode


FRACTIONAL_INCLUSION_RULES = ("centroid", "any", "all", "atoms")


def _require_finite_periodic_components(crystal: CrystalStructure, instances: List[CrystalAtomInstance], options=None) -> None:
    """Reject a covalent periodic graph containing nonzero lattice cycles."""
    if not instances:
        return
    from scipy.spatial import cKDTree
    from molecule_editor.crystal import packing as p

    fracs = np.asarray([instance.frac for instance in instances]) % 1.0
    max_distance = 2.35
    bounds = max_distance * np.linalg.norm(crystal.cell.cart_to_frac, axis=0)
    radius = max_distance * np.linalg.norm(crystal.cell.cart_to_frac, ord=2)
    tree = cKDTree(fracs, boxsize=1.0)
    adjacency: list[list[tuple[int, np.ndarray]]] = [[] for _ in instances]
    pairs = ((i, j) for i in range(len(instances)) for j in tree.query_ball_point(fracs[i], radius) if j >= i)
    for pair_number, (i, j) in enumerate(pairs):
        if pair_number > MAX_ATOMS * 16:
            raise ValueError("周期結合の探索候補が多すぎます。範囲内の原子として表示してください。")
        if pair_number % 128 == 0:
            check_parser_cancelled(options, phase="packing_periodic_graph", path=crystal.path)
        a, b = instances[i], instances[j]
        delta = fracs[j] - fracs[i]
        shifts = [range(int(np.ceil(-value - bound)), int(np.floor(-value + bound)) + 1)
                  for value, bound in zip(delta, bounds)]
        if int(np.prod([len(part) for part in shifts])) > MAX_ATOMS:
            raise ValueError("単位胞が小さすぎるため周期結合の探索を中止しました。")
        scale = 1.16 if "H" in {a.element, b.element} else 1.22
        cutoff = min(max_distance, scale * (p._radius(a.element) + p._radius(b.element)) + 0.08)
        for shift in product(*shifts):
            translation = np.rint(a.frac - fracs[i] + fracs[j] + shift - b.frac).astype(np.int64)
            if p._same_disorder_exclusion(a, b, translation=translation):
                continue
            distance = np.linalg.norm(crystal.cell.frac_to_cartesian(delta + shift))
            if 0.25 <= distance <= cutoff:
                offset = np.asarray(shift, dtype=np.int64)
                adjacency[i].append((j, offset))
                adjacency[j].append((i, -offset))
    potentials: dict[int, np.ndarray] = {}
    for root in range(len(instances)):
        if root in potentials:
            continue
        potentials[root] = np.zeros(3, dtype=np.int64)
        pending = [root]
        while pending:
            i = pending.pop()
            for j, offset in adjacency[i]:
                expected = potentials[i] + offset
                if j in potentials:
                    if not np.array_equal(potentials[j], expected):
                        raise ValueError("周期的に連結した網目を検出しました。完全分子の包含規則を使用できません。範囲内の原子として表示してください。")
                else:
                    potentials[j] = expected
                    pending.append(j)


def _fractional_bounds(bounds) -> np.ndarray:
    values = np.asarray(bounds, dtype=np.float64)
    if values.shape != (3, 2) or not np.isfinite(values).all() or np.any(values[:, 0] >= values[:, 1]):
        raise ValueError("分率座標の範囲には各軸の有限な最小値と、それを上回る最大値が必要です。")
    return values


def _translation_ranges(points: np.ndarray, bounds: np.ndarray, inclusion: str) -> list[range]:
    if inclusion == "centroid":
        lower = upper = points.mean(axis=0)
    else:
        lower, upper = points.min(axis=0), points.max(axis=0)
    if inclusion == "all":
        first = np.ceil(bounds[:, 0] - lower - 1e-10).astype(np.int64)
        stop = np.ceil(bounds[:, 1] - upper - 1e-10).astype(np.int64)
    else:
        first = np.ceil(bounds[:, 0] - upper - 1e-10).astype(np.int64)
        stop = np.ceil(bounds[:, 1] - lower - 1e-10).astype(np.int64)
    return [range(int(start), int(end)) for start, end in zip(first, stop)]


def expand_fractional_packing(
    crystal: CrystalStructure,
    bounds,
    inclusion: str = "centroid",
    *,
    options=None,
) -> tuple[List[CrystalAtomInstance], tuple[tuple[int, int], ...], List[Bond], List[tuple[int, int, int]]]:
    """Apply a half-open fractional box to complete source molecules or atoms.

    Molecules are completed once in an unwrapped frame. Translation ranges are
    derived from their actual extents, including molecules wider than a cell.
    Centroids always use source non-hydrogen atoms, falling back to all atoms.
    """
    from molecule_editor.crystal import packing as p

    limits = _fractional_bounds(bounds)
    if inclusion not in FRACTIONAL_INCLUSION_RULES:
        raise ValueError(f"Unknown fractional packing inclusion rule: {inclusion}")
    check_parser_cancelled(options, phase="fractional_packing_start", path=crystal.path)
    cell_ranges = tuple((int(np.floor(low)), int(np.ceil(high))) for low, high in limits)
    if inclusion == "atoms":
        from molecule_editor.crystal.raw_symmetry import expand_raw_asu_symmetry_ranges

        raw, _, _ = expand_raw_asu_symmetry_ranges(crystal, ((0, 1),) * 3, deduplicate=False)
        components = [[instance] for instance in raw]
    else:
        unit, _, bonds, _ = expand_complete_packing_ranges(crystal, ((0, 1),) * 3, options=options)
        warning = crystal.metadata.get("packing_completion_warning")
        if warning:
            raise ValueError(str(warning))
        _require_finite_periodic_components(crystal, unit, options)
        component_ids = p.connected_components(len(unit), bonds)
        grouped: dict[int, list[CrystalAtomInstance]] = {}
        for instance, component_id in zip(unit, component_ids):
            grouped.setdefault(component_id, []).append(instance)
        components = list(grouped.values())

    output: List[CrystalAtomInstance] = []
    display_shifts: List[tuple[int, int, int]] = []
    seen: set[tuple] = set()
    plans = []
    total = 0
    examined = 0
    for component in components:
        check_parser_cancelled(options, phase="fractional_packing_component", path=crystal.path)
        points = np.asarray([instance.frac for instance in component])
        source_points = points
        if inclusion == "centroid":
            heavy = [i for i, instance in enumerate(component) if instance.element not in {"H", "D"}]
            source_points = points[heavy] if heavy else points
        shift_ranges = _translation_ranges(source_points, limits, inclusion)
        count = int(np.prod([len(part) for part in shift_ranges]))
        if count * len(component) > MAX_ATOMS * 8:
            raise ValueError("分率座標の探索範囲が大きすぎます。表示範囲を小さくしてください。")
        total += count
        plans.append((component, points, shift_ranges))
    report_parser_progress(options, "fractional_packing", total=total, path=crystal.path, parser="crystal")
    for component, points, shift_ranges in plans:
        for shift in product(*shift_ranges):
            examined += 1
            if examined % 128 == 0:
                check_parser_cancelled(options, phase="fractional_packing_translate", path=crystal.path)
                report_parser_progress(options, "fractional_packing", current=examined, total=total,
                                       path=crystal.path, parser="crystal", atom_count=len(output))
            shifted = points + shift
            inside = np.all((shifted >= limits[:, 0] - 1e-10) & (shifted < limits[:, 1] - 1e-10), axis=1)
            if inclusion == "all" and not inside.all():
                continue
            if inclusion == "any" and not inside.any():
                continue
            selected = np.flatnonzero(inside) if inclusion == "atoms" else range(len(component))
            for index in selected:
                instance = component[index]
                frac = shifted[index]
                key = (instance.site_index, tuple(np.round(frac, 8)))
                if key in seen:
                    continue
                seen.add(key)
                if len(output) >= MAX_ATOMS:
                    raise ValueError(f"表示対象が上限の {MAX_ATOMS:,} 原子を超えます。表示範囲を小さくしてください。")
                output.append(replace(instance, frac=frac, cart=crystal.cell.frac_to_cartesian(frac),
                                      cell_shift=tuple(int(x + y) for x, y in zip(instance.cell_shift, shift)),
                                      disorder_assembly_shift=tuple(int(x + y) for x, y in zip(instance.disorder_assembly_shift or instance.cell_shift, shift))))
                display_shifts.append(tuple(int(x) for x in shift))
    report_parser_progress(options, "fractional_packing_bonds", path=crystal.path, parser="crystal")
    bonds = p.infer_display_bonds(output, crystal=crystal, options=options)
    return output, cell_ranges, bonds, display_shifts


def _has_cross_symmetry_bond(crystal: CrystalStructure, instances: List[CrystalAtomInstance]) -> bool:
    """Find covalent links that an individual ASU image cannot complete."""
    if len({inst.symop_index for inst in instances}) < 2:
        return False
    from scipy.spatial import cKDTree
    from molecule_editor.crystal import packing as p

    fracs = np.asarray([inst.frac for inst in instances]) % 1.0
    max_distance = 2.35
    reciprocal_lengths = np.linalg.norm(crystal.cell.cart_to_frac, axis=0)
    bounds = max_distance * reciprocal_lengths
    search_radius = max_distance * np.linalg.norm(crystal.cell.cart_to_frac, ord=2)
    pairs = cKDTree(fracs, boxsize=1.0).query_pairs(search_radius)
    for i, j in pairs:
        a, b = instances[i], instances[j]
        if a.symop_index == b.symop_index or p._same_disorder_exclusion(a, b):
            continue
        delta = fracs[j] - fracs[i]
        shift_ranges = [
            range(int(np.ceil(-value - bound)), int(np.floor(-value + bound)) + 1)
            for value, bound in zip(delta, bounds)
        ]
        scale = 1.16 if "H" in {a.element, b.element} else 1.22
        cutoff = min(max_distance, scale * (p._radius(a.element) + p._radius(b.element)) + 0.08)
        for shift in product(*shift_ranges):
            distance = np.linalg.norm(crystal.cell.frac_to_cartesian(delta + shift))
            if 0.25 <= distance <= cutoff:
                return True
    return False


def _completed_symmetry_packing(
    crystal: CrystalStructure,
    seed_instances: List[CrystalAtomInstance],
    ranges: tuple[tuple[int, int], tuple[int, int], tuple[int, int]],
    *,
    options=None,
) -> tuple[List[CrystalAtomInstance], List[tuple[int, int, int]]]:
    """Complete finite representatives once, then translate into display cells."""
    from molecule_editor.crystal import packing as p

    seed_records = [
        {
            "site_index": inst.site_index,
            "symop_index": inst.symop_index,
            "cell_shift": inst.cell_shift,
            "frac": inst.frac,
            "cart": inst.cart,
        }
        for inst in seed_instances
    ]
    anchored = p.anchor_seed_records(crystal, seed_records)
    candidates, _, components, component_map, seeds, center, padding = p._component_completion_analysis(
        crystal, anchored, padding=2
    )
    representatives: list[list[CrystalAtomInstance]] = []
    seen: set[tuple] = set()
    for component_id in dict.fromkeys(components[index] for index in seeds):
        check_parser_cancelled(options, phase="packing_complete_component", path=crystal.path)
        indices = component_map[component_id]
        if p._touches_completion_boundary(candidates, indices, center, padding):
            raise ValueError("対称性をまたぐ成分が探索境界まで連結しています。有限範囲のプレビューを表示します。")
        component = [candidates[index] for index in indices]
        # Retain the existing minimum-coordinate packing frame, including
        # molecules whose far end extends beyond the requested cell.
        offset = np.floor(np.min([inst.frac for inst in component], axis=0) + 1e-10).astype(np.int64)
        normalized = [
            replace(
                inst,
                frac=inst.frac - offset,
                cart=crystal.cell.frac_to_cartesian(inst.frac - offset),
                cell_shift=tuple(int(x - y) for x, y in zip(inst.cell_shift, offset)),
                disorder_assembly_shift=tuple(int(x - y) for x, y in zip(inst.disorder_assembly_shift or inst.cell_shift, offset)),
            )
            for inst in component
        ]
        key = tuple(sorted((inst.site_index, tuple(np.round(inst.frac, 5))) for inst in normalized))
        if key not in seen:
            seen.add(key)
            representatives.append(normalized)
    cell_count = int(np.prod([stop - start for start, stop in ranges]))
    atom_count = sum(len(component) for component in representatives) * cell_count
    if atom_count > MAX_ATOMS:
        raise ValueError(f"完全分子のパッキングが {int(atom_count):,} 原子を超えます。表示範囲を小さくしてください。")
    instances: list[CrystalAtomInstance] = []
    display_shifts = []
    for shift in product(*(range(start, stop) for start, stop in ranges)):
        check_parser_cancelled(options, phase="packing_translate_cell", path=crystal.path)
        for component in representatives:
            for inst in component:
                frac = inst.frac + shift
                instances.append(replace(
                    inst,
                    frac=frac,
                    cart=crystal.cell.frac_to_cartesian(frac),
                    cell_shift=tuple(int(x + y) for x, y in zip(inst.cell_shift, shift)),
                    disorder_assembly_shift=tuple(int(x + y) for x, y in zip(inst.disorder_assembly_shift or inst.cell_shift, shift)),
                ))
                display_shifts.append(shift)
    return instances, display_shifts


def expand_complete_packing_ranges(
    crystal: CrystalStructure,
    ranges: tuple[tuple[int, int], tuple[int, int], tuple[int, int]],
    *,
    options=None,
) -> tuple[List[CrystalAtomInstance], tuple[tuple[int, int], tuple[int, int], tuple[int, int]], List[Bond], List[tuple[int, int, int]]]:
    """Build a molecule-preserving packing view for an explicit cell range."""
    from molecule_editor.crystal import packing as p

    check_parser_cancelled(options, phase="packing_symmetry_start", path=crystal.path)
    images = generate_asu_images(crystal, ranges)
    check_parser_cancelled(options, phase="packing_symmetry_complete", path=crystal.path)
    instances, display_shifts = flatten_images(images)
    if len(crystal.symmetry_ops) > 1:
        unit_ranges = ((0, 1), (0, 1), (0, 1))
        if ranges == unit_ranges:
            unit_instances = instances
        else:
            unit_instances, _ = flatten_images(generate_asu_images(crystal, unit_ranges))
        if _has_cross_symmetry_bond(crystal, unit_instances):
            try:
                instances, display_shifts = _completed_symmetry_packing(crystal, unit_instances, ranges, options=options)
                crystal.metadata.pop("packing_completion_warning", None)
            except ValueError as exc:
                crystal.metadata["packing_completion_warning"] = str(exc)
    check_parser_cancelled(options, phase="packing_bonds", path=crystal.path)
    bonds = p.infer_display_bonds(instances, crystal=crystal, options=options)
    return instances, ranges, bonds, display_shifts


def expand_complete_packing_molecules(
    crystal: CrystalStructure,
    mode: str,
) -> tuple[List[CrystalAtomInstance], tuple[tuple[int, int], tuple[int, int], tuple[int, int]], List[Bond], List[tuple[int, int, int]]]:
    """Build unit-cell/packing views by direct ASU symmetry expansion.

    Earlier molecule-complete packing first created a padded search supercell and
    then recovered complete molecules by covalent-component traversal.  That is
    useful for boundary-split fragments, but large CIFs can exceed the candidate
    atom limit before anything is displayed.  Packing views are now generated in
    the display range directly: each asymmetric-unit image is transformed by one
    symmetry operation and translated as a whole into the target cell.  This
    keeps molecular ASUs intact and avoids a separate completion search.
    """
    return expand_complete_packing_ranges(crystal, ranges_for_packing_mode(mode))
