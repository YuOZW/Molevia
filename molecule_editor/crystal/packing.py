from __future__ import annotations

from collections import deque
import re
from math import ceil
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from molecule_editor.config.constants import MAX_ATOMS, CRYSTAL_VIEW_LABELS
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalBondRecord, CrystalStructure
from molecule_editor.crystal.spacegroup_symmetry import display_symmetry_code_formatter
from molecule_editor.crystal.display_ranges import component_index_map as _component_index_map, seed_display_ranges as _seed_display_ranges, source_display_ranges as _source_display_ranges, subset_bonds as _subset_bonds
from molecule_editor.crystal.seed_anchor import anchor_seed_records, normalized_shift as _normalized_shift, seed_indices_from_records
from molecule_editor.crystal.environment_service import (
    build_environment_from_molecule as _build_environment_from_molecule,
    build_environment_result as _build_environment_result,
    CrystalEnvironmentRequest as _CrystalEnvironmentRequest,
    grow_components_by_interactions as _grow_components_by_interactions,
    instance_record_from_molecule as _environment_instance_record,
    seed_indices_in_instances as _environment_seed_indices,
    seed_records_from_molecule as _environment_seed_records,
)
from molecule_editor.crystal.completion import component_completion_analysis as _component_completion_analysis, fallback_asymmetric_instance as _fallback_asymmetric_instance
from molecule_editor.native.crystal import component_indices_from_seeds_native, component_indices_for_component_ids_native
from molecule_editor.crystal.display_cache import clone_cached_display_molecule, display_cache_dict, display_cache_key
from molecule_editor.crystal.display_connectivity import (
    _identity_symop_index,
    _radius,
    _same_disorder_exclusion,
    component_colors,
    connected_components,
    infer_display_bonds,
)

def _dedup_key(site_index: int, frac: np.ndarray, shift_sensitive: bool = False) -> tuple:
    if shift_sensitive:
        return (site_index, tuple(np.round(frac, 5)))
    return (site_index, tuple(np.round(frac % 1.0, 5)))


def _instance_sort_key(item: tuple[int, int, int, int]) -> tuple[int, int, int, int, int]:
    sym_idx, ia, ib, ic = item
    shift_norm = abs(ia) + abs(ib) + abs(ic)
    is_center = 0 if (ia, ib, ic) == (0, 0, 0) else 1
    return (is_center, shift_norm, sym_idx, ia, ib + ic)

def _expanded_neighborhood_instances(
    crystal: CrystalStructure,
    *,
    padding: int = 2,
    center_shift: tuple[int, int, int] = (0, 0, 0),
    preferred_symop_index: Optional[int] = None,
) -> tuple[List[CrystalAtomInstance], tuple[tuple[int, int], tuple[int, int], tuple[int, int]]]:
    """Build a symmetry/cell-shift neighborhood for molecule completion.

    The source CrystalStructure remains untouched.  Duplicates from special
    positions are removed by absolute fractional coordinate, but the identity
    operation in the central cell is generated first so asymmetric-unit atoms are
    kept as seedable instances.
    """
    pad = max(1, int(padding))
    ca, cb, cc = (int(center_shift[0]), int(center_shift[1]), int(center_shift[2]))
    ranges = ((ca - pad, ca + pad + 1), (cb - pad, cb + pad + 1), (cc - pad, cc + pad + 1))

    identity_idx = _identity_symop_index(crystal) if preferred_symop_index is None else int(preferred_symop_index)
    sym_indices = list(range(len(crystal.symmetry_ops))) or [0]
    if identity_idx in sym_indices:
        sym_indices.remove(identity_idx)
        sym_indices.insert(0, identity_idx)

    order: List[tuple[int, int, int, int]] = []
    for ia in range(ranges[0][0], ranges[0][1]):
        for ib in range(ranges[1][0], ranges[1][1]):
            for ic in range(ranges[2][0], ranges[2][1]):
                for sym_idx in sym_indices:
                    order.append((sym_idx, ia, ib, ic))
    order.sort(key=_instance_sort_key)

    instances: List[CrystalAtomInstance] = []
    seen: set[tuple] = set()
    for sym_idx, ia, ib, ic in order:
        try:
            op = crystal.symmetry_ops[int(sym_idx)]
        except Exception:
            continue
        shift = np.array([ia, ib, ic], dtype=np.float64)
        shift_tuple = (int(ia), int(ib), int(ic))
        for site_idx, site in enumerate(crystal.sites_asym):
            frac_raw = op.apply(site.frac)
            frac = np.asarray(frac_raw, dtype=np.float64) + shift
            key = _dedup_key(site_idx, frac, shift_sensitive=True)
            if key in seen:
                continue
            seen.add(key)
            instances.append(
                CrystalAtomInstance(
                    site_index=site_idx,
                    symop_index=int(sym_idx),
                    cell_shift=shift_tuple,
                    frac=frac,
                    cart=crystal.cell.frac_to_cartesian(frac),
                    element=site.element,
                    label=site.label,
                    occupancy=site.occupancy,
                    disorder_assembly=site.disorder_assembly,
                    disorder_group=site.disorder_group,
                    uiso=site.uiso,
                    uij=site.uij,
                    disorder_assembly_shift=shift_tuple,
                )
            )
    return instances, ranges

def _ranges_for_instances(instances: Sequence[CrystalAtomInstance]) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]]:
    if not instances:
        return ((0, 1), (0, 1), (0, 1))
    shifts = np.asarray([inst.cell_shift for inst in instances], dtype=np.int64)
    mins = shifts.min(axis=0)
    maxs = shifts.max(axis=0) + 1
    return ((int(mins[0]), int(maxs[0])), (int(mins[1]), int(maxs[1])), (int(mins[2]), int(maxs[2])))

def _expand_crystal_instances(
    crystal: CrystalStructure,
    mode: str,
) -> Tuple[List[CrystalAtomInstance], Tuple[Tuple[int, int], Tuple[int, int], Tuple[int, int]]]:
    if mode == "complete_asymmetric_molecules":
        return expand_complete_asymmetric_molecules(crystal)
    if mode == "packing_3x3x3":
        ranges = ((0, 3), (0, 3), (0, 3))
    elif mode == "packing_2x2x2":
        ranges = ((0, 2), (0, 2), (0, 2))
    else:
        ranges = ((0, 1), (0, 1), (0, 1))

    instances: List[CrystalAtomInstance] = []
    seen: set[tuple] = set()

    if mode == "asymmetric":
        identity_idx = _identity_symop_index(crystal)
        for i, site in enumerate(crystal.sites_asym):
            frac = np.asarray(site.frac, dtype=np.float64)
            cart = crystal.cell.frac_to_cartesian(frac)
            instances.append(
                CrystalAtomInstance(
                    site_index=i,
                    symop_index=identity_idx,
                    cell_shift=(0, 0, 0),
                    frac=frac,
                    cart=cart,
                    element=site.element,
                    label=site.label,
                    occupancy=site.occupancy,
                    disorder_assembly=site.disorder_assembly,
                    disorder_group=site.disorder_group,
                    uiso=site.uiso,
                    uij=site.uij,
                    disorder_assembly_shift=(0, 0, 0),
                )
            )
        return instances, ranges

    # For unit-cell/packing views, build one unique unit cell and replicate it.
    unit_instances: List[CrystalAtomInstance] = []
    for sym_idx, op in enumerate(crystal.symmetry_ops):
        for site_idx, site in enumerate(crystal.sites_asym):
            frac_raw = op.apply(site.frac)
            frac_unit = frac_raw - np.floor(frac_raw)
            key = _dedup_key(site_idx, frac_unit, shift_sensitive=False)
            if key in seen:
                continue
            seen.add(key)
            unit_instances.append(
                CrystalAtomInstance(
                    site_index=site_idx,
                    symop_index=sym_idx,
                    cell_shift=tuple(int(x) for x in -np.floor(frac_raw)),
                    frac=frac_unit,
                    cart=crystal.cell.frac_to_cartesian(frac_unit),
                    element=site.element,
                    label=site.label,
                    occupancy=site.occupancy,
                    disorder_assembly=site.disorder_assembly,
                    disorder_group=site.disorder_group,
                    uiso=site.uiso,
                    uij=site.uij,
                    disorder_assembly_shift=(0, 0, 0),
                )
            )

    for ia in range(ranges[0][0], ranges[0][1]):
        for ib in range(ranges[1][0], ranges[1][1]):
            for ic in range(ranges[2][0], ranges[2][1]):
                shift = np.array([ia, ib, ic], dtype=np.float64)
                shift_tuple = (int(ia), int(ib), int(ic))
                for inst in unit_instances:
                    frac = inst.frac + shift
                    instances.append(
                        CrystalAtomInstance(
                            site_index=inst.site_index,
                            symop_index=inst.symop_index,
                            cell_shift=tuple(int(x + y) for x, y in zip(inst.cell_shift, shift_tuple)),
                            frac=frac,
                            cart=crystal.cell.frac_to_cartesian(frac),
                            element=inst.element,
                            label=inst.label,
                            occupancy=inst.occupancy,
                            disorder_assembly=inst.disorder_assembly,
                            disorder_group=inst.disorder_group,
                            uiso=inst.uiso,
                            uij=inst.uij,
                            disorder_assembly_shift=shift_tuple,
                        )
                    )
    return instances, ranges

def expand_crystal(
    crystal: CrystalStructure,
    mode: str,
) -> Tuple[List[CrystalAtomInstance], Tuple[Tuple[int, int], Tuple[int, int], Tuple[int, int]]]:
    from molecule_editor.crystal.display_service import CrystalDisplayRequest, build_crystal_display

    request = CrystalDisplayRequest(crystal=crystal, mode=mode, molecule_preserving_packing=False)
    result = build_crystal_display(request)
    return result.instances, result.cell_ranges

def _component_indices(component_ids: Sequence[int], component_set: set[int]) -> List[int]:
    native = component_indices_for_component_ids_native(component_ids, sorted(int(x) for x in component_set))
    if native is not None:
        return native
    return [i for i, cid in enumerate(component_ids) if int(cid) in component_set]

def _seed_records_for_asymmetric_unit(crystal: CrystalStructure) -> List[Dict[str, Any]]:
    identity_idx = _identity_symop_index(crystal)
    return [
        {
            "site_index": int(i),
            "symop_index": int(identity_idx),
            "cell_shift": (0, 0, 0),
            "cart": crystal.cell.frac_to_cartesian(np.asarray(site.frac, dtype=np.float64)),
        }
        for i, site in enumerate(crystal.sites_asym)
    ]

def _instance_record(source: Molecule, atom_index: int) -> Optional[Dict[str, Any]]:
    """Backward-compatible wrapper for crystal environment seed records."""
    return _environment_instance_record(source, atom_index)

def _component_from_bonds(n_atoms: int, bonds: Sequence[Bond], seeds: Sequence[int], *, max_atoms: int = MAX_ATOMS) -> List[int]:
    components = connected_components(int(n_atoms), bonds)
    native_indices = component_indices_from_seeds_native(components, seeds)
    if native_indices is not None:
        if len(native_indices) > int(max_atoms):
            raise ValueError(f"選択分子候補が {len(native_indices):,} 原子を超えました。無限連結構造または大きすぎる構造の可能性があるため全体表示を中止しました。")
        return native_indices
    adjacency: List[List[int]] = [[] for _ in range(n_atoms)]
    for bond in bonds:
        if 0 <= bond.i < n_atoms and 0 <= bond.j < n_atoms:
            adjacency[bond.i].append(bond.j); adjacency[bond.j].append(bond.i)
    seen: set[int] = {int(i) for i in seeds if 0 <= int(i) < n_atoms}
    q: deque[int] = deque(sorted(seen))
    while q:
        i = q.popleft()
        if len(seen) > int(max_atoms):
            raise ValueError(f"選択分子候補が {len(seen):,} 原子を超えました。無限連結構造または大きすぎる構造の可能性があるため全体表示を中止しました。")
        for j in adjacency[i]:
            if j not in seen:
                seen.add(int(j)); q.append(int(j))
    return sorted(seen)

def _touches_completion_boundary(instances: Sequence[CrystalAtomInstance], indices: Sequence[int], center: tuple[int, int, int], padding: int) -> bool:
    if not indices:
        return False
    lo = np.asarray(center, dtype=np.int64) - int(padding)
    hi = np.asarray(center, dtype=np.int64) + int(padding)
    shifts = np.asarray([instances[int(i)].cell_shift for i in indices], dtype=np.int64)
    return bool(np.any(shifts <= lo[None, :]) or np.any(shifts >= hi[None, :]))

def _selected_component_instances_bounded(
    crystal: CrystalStructure,
    seed_records: Sequence[Dict[str, Any]],
) -> tuple[
    List[CrystalAtomInstance],
    tuple[tuple[int, int], tuple[int, int], tuple[int, int]],
    Dict[str, Any],
    List[Bond],
]:
    instances, bonds, components, comp_map, seed_indices, center_shift, padding = _component_completion_analysis(crystal, seed_records, padding=2)
    selected_components = {int(components[i]) for i in seed_indices if 0 <= int(i) < len(components)}
    component_indices: List[int] = []
    for cid in sorted(selected_components):
        component_indices.extend(comp_map.get(int(cid), []))
    component_indices = sorted(set(component_indices))
    last_count = len(component_indices)
    if component_indices and not _touches_completion_boundary(instances, component_indices, center_shift, padding):
        selected = [instances[i] for i in component_indices]
        selected_bonds = _subset_bonds(bonds, component_indices)
        return (
            selected,
            _ranges_for_instances(selected),
            {"padding": padding, "candidate_atoms": len(instances), "component_atoms": len(selected), "bounded": True, "algorithm": "single_pass_components"},
            selected_bonds,
        )
    raise ValueError(
        "選択成分が探索境界まで連結しています。配位高分子・共有結合性ネットワークなどの無限連結構造、または非常に大きい分子の可能性があるため、"
        f"選択分子の全体表示を中止しました（候補成分 {last_count:,} 原子）。代わりに『選択分子の周囲を表示』を使用してください。"
    )

def _filter_instances_by_components(
    instances: Sequence[CrystalAtomInstance],
    component_ids: Sequence[int],
    component_set: set[int],
) -> List[CrystalAtomInstance]:
    selected = _component_indices(component_ids, component_set)
    return [instances[i] for i in selected]

def expand_complete_asymmetric_molecules(
    crystal: CrystalStructure,
) -> Tuple[List[CrystalAtomInstance], Tuple[Tuple[int, int], Tuple[int, int], Tuple[int, int]]]:
    # Complete one representative molecule for each asymmetric-unit molecular
    # component.  Seeding all asymmetric sites at once duplicates boundary-split
    # molecules (one image for each split fragment), so process seeds lazily and
    # mark all asymmetric site indices covered by each completed component.
    seed_records = anchor_seed_records(crystal, _seed_records_for_asymmetric_unit(crystal))
    if not seed_records:
        return expand_crystal(crystal, "asymmetric")

    try:
        instances, bonds, components, comp_map, _seed_indices, center_shift, padding = _component_completion_analysis(crystal, seed_records, padding=2)
    except ValueError:
        return expand_crystal(crystal, "asymmetric")

    remaining_sites = {int(rec.get("site_index", -1)) for rec in seed_records}
    remaining_sites.discard(-1)
    completed: List[CrystalAtomInstance] = []
    completed_source_indices: List[int] = []
    seen_instances: set[tuple] = set()
    for rec in seed_records:
        site_idx = int(rec.get("site_index", -1))
        if site_idx not in remaining_sites:
            continue
        seed_idx = -1
        seed_for_record = seed_indices_from_records(instances, [rec])
        if seed_for_record:
            seed_idx = int(seed_for_record[0])
        selected_indices: List[int] = []
        if 0 <= seed_idx < len(components):
            selected_indices = list(comp_map.get(int(components[seed_idx]), []))
        use_component = bool(selected_indices) and not _touches_completion_boundary(instances, selected_indices, center_shift, padding)
        if use_component:
            selected = [instances[i] for i in selected_indices]
            source_indices = [int(i) for i in selected_indices]
        else:
            # Infinite networks cannot be represented as finite molecules.  Keep
            # the displayed ASU atom so default loading stays responsive.
            fallback = instances[seed_idx] if 0 <= seed_idx < len(instances) else _fallback_asymmetric_instance(crystal, site_idx)
            if fallback is None:
                continue
            selected = [fallback]
            source_indices = [int(seed_idx)] if 0 <= seed_idx < len(instances) else []

        covered_sites = {int(inst.site_index) for inst in selected}
        remaining_sites.difference_update(covered_sites)
        for inst, source_idx in zip(selected, source_indices or [-1] * len(selected)):
            key = (int(inst.site_index), int(inst.symop_index), tuple(int(x) for x in inst.cell_shift), tuple(np.round(np.asarray(inst.frac, dtype=np.float64), 5)))
            if key in seen_instances:
                continue
            seen_instances.add(key)
            completed.append(inst)
            if 0 <= int(source_idx) < len(instances):
                completed_source_indices.append(int(source_idx))
    if not completed:
        return expand_crystal(crystal, "asymmetric")
    precomputed_bonds = _subset_bonds(bonds, completed_source_indices) if len(completed_source_indices) == len(completed) else None
    # Store the precomputed bonds temporarily on the CrystalStructure metadata so
    # build_display_molecule can avoid a second O(n log n) bond perception pass.
    if precomputed_bonds is not None:
        try:
            crystal.metadata["_last_complete_asymmetric_bonds"] = precomputed_bonds
        except Exception:
            pass
    return completed, _seed_display_ranges(seed_records)




def _cell_padding_for_radius(crystal: CrystalStructure, radius: float) -> int:
    try:
        vecs = np.asarray(crystal.cell.frac_to_cart, dtype=np.float64)
        lengths = np.linalg.norm(vecs, axis=1)
        min_len = float(np.min(lengths[lengths > 1.0e-9]))
    except Exception:
        min_len = 5.0
    if not np.isfinite(min_len) or min_len <= 1.0e-9:
        min_len = 5.0
    return max(2, min(4, int(ceil(max(0.0, float(radius)) / min_len)) + 2))

def _source_seed_records(source: Molecule, selected_indices: Sequence[int]) -> List[Dict[str, Any]]:
    """Backward-compatible wrapper for selected crystal seed collection."""
    return _environment_seed_records(source, selected_indices)

def _environment_instances_from_seed_records(
    crystal: CrystalStructure,
    seed_records: Sequence[Dict[str, Any]],
    radius: float,
) -> tuple[List[CrystalAtomInstance], tuple[tuple[int, int], tuple[int, int], tuple[int, int]]]:
    """Backward-compatible wrapper around the shared environment service."""
    result = _build_environment_result(
        _CrystalEnvironmentRequest(
            crystal=crystal,
            seed_records=seed_records,
            radius=float(radius),
        )
    )
    return list(result.instances), result.cell_ranges

def _crystal_molecule_from_instances(
    crystal: CrystalStructure,
    instances: Sequence[CrystalAtomInstance],
    *,
    mode: str,
    label: str,
    color_by_molecule: bool = False,
    ranges: Optional[tuple[tuple[int, int], tuple[int, int], tuple[int, int]]] = None,
    extra_metadata: Optional[Dict[str, Any]] = None,
    precomputed_bonds: Optional[Sequence[Bond]] = None,
    instance_display_shifts: Optional[Sequence[tuple[int, int, int]]] = None,
    options=None,
) -> Molecule:
    if len(instances) > MAX_ATOMS:
        raise ValueError(f"表示対象が {len(instances):,} 原子になりました。現在の上限は {MAX_ATOMS:,} 原子です。表示範囲を小さくしてください。")
    atoms = [Atom(inst.element, float(inst.cart[0]), float(inst.cart[1]), float(inst.cart[2])) for inst in instances]
    bonds = list(precomputed_bonds) if precomputed_bonds is not None else infer_display_bonds(instances, crystal=crystal, options=options)
    components = connected_components(len(atoms), bonds)
    cell_ranges = ranges if ranges is not None else _ranges_for_instances(instances)
    format_symmetry_code = display_symmetry_code_formatter(crystal)

    metadata: Dict[str, Any] = {
        "tree_kind": "crystal",
        "crystal_view": True,
        "crystal_display_mode": mode,
        "crystal_display_label": label,
        "crystal_structure": crystal,
        "crystal_unit_cell": crystal.cell.as_metadata(),
        "crystal_cell_ranges": cell_ranges,
        "crystal_summary": crystal.summary_dict(),
        "crystal_instances": [
            {
                "site_index": inst.site_index,
                "symop_index": inst.symop_index,
                "symop_text": crystal.symmetry_ops[int(inst.symop_index)].text if 0 <= int(inst.symop_index) < len(crystal.symmetry_ops) else "",
                "symmetry_code": format_symmetry_code(inst.symop_index, inst.cell_shift),
                "cell_shift": tuple(inst.cell_shift),
                "display_cell_shift": tuple(instance_display_shifts[i]) if instance_display_shifts is not None and i < len(instance_display_shifts) else tuple(inst.cell_shift),
                "frac": [float(v) for v in inst.frac],
                "cart": [float(v) for v in inst.cart],
                "label": inst.label,
                "occupancy": inst.occupancy,
                "disorder_assembly": inst.disorder_assembly,
                "disorder_group": inst.disorder_group,
                "disorder_assembly_shift": tuple(inst.cell_shift if inst.disorder_assembly_shift is None else inst.disorder_assembly_shift),
                "uiso": None if inst.uiso is None else float(inst.uiso),
                "uij": None if inst.uij is None else np.asarray(inst.uij, dtype=np.float64).tolist(),
                "component_id": int(components[i]) if i < len(components) else -1,
            }
            for i, inst in enumerate(instances)
        ],
        "crystal_component_ids": components,
        "crystal_component_count": (max(components) + 1) if components else 0,
        "crystal_color_by_molecule": bool(color_by_molecule),
    }
    try:
        from molecule_editor.crystal.disorder_adp_ui import disorder_adp_roundtrip_metadata, build_disorder_component_options

        metadata["cif_roundtrip_metadata"] = disorder_adp_roundtrip_metadata(crystal)
        # Disorder component enumeration is UI metadata.  Keep large-ASU packing
        # construction fast and defer exhaustive component options to dialogs.
        if len(crystal.sites_asym) <= 400:
            metadata["crystal_disorder_components"] = [component.__dict__.copy() for component in build_disorder_component_options(crystal.sites_asym)]
        else:
            metadata["crystal_disorder_components"] = []
            metadata["crystal_disorder_components_deferred"] = True
    except Exception:
        pass
    if extra_metadata:
        metadata.update(extra_metadata)
    mol = Molecule(
        name=f"{crystal.name} - {label}",
        path=crystal.path,
        atoms=atoms,
        bonds=bonds,
        source_format="cif",
        read_only=True,
        comment=label,
        metadata=metadata,
    )
    if color_by_molecule:
        mol.metadata["atom_colors_u8"] = component_colors(components)
    annotate_document_kind(mol, DocumentKind.CRYSTAL)
    return mol

def build_display_molecule(crystal: CrystalStructure, mode: str = "unit_cell", *, color_by_molecule: bool = False) -> Molecule:
    from molecule_editor.crystal.display_service import CrystalDisplayRequest, build_crystal_display

    cache_key = display_cache_key("display", str(mode), color_by_molecule=bool(color_by_molecule))
    cache = display_cache_dict(crystal)
    cached = cache.get(cache_key)
    if isinstance(cached, Molecule):
        out = clone_cached_display_molecule(cached, cache_hit=True)
        out.metadata["crystal_display_cache_key"] = cache_key
        out.metadata["crystal_display_cache_kind"] = "display_molecule"
        return out

    result = build_crystal_display(
        CrystalDisplayRequest(
            crystal=crystal,
            mode=mode,
            color_by_molecule=bool(color_by_molecule),
            molecule_preserving_packing=True,
        )
    )
    mol = _crystal_molecule_from_instances(
        crystal,
        result.instances,
        mode=result.mode,
        label=result.label,
        color_by_molecule=bool(result.request.color_by_molecule),
        ranges=result.cell_ranges,
        extra_metadata={**dict(result.metadata), "crystal_display_cache_key": cache_key, "crystal_display_cache_kind": "display_molecule", "crystal_display_cache_hit": False},
        precomputed_bonds=result.precomputed_bonds,
        instance_display_shifts=result.instance_display_shifts,
    )
    cache[cache_key] = clone_cached_display_molecule(mol, cache_hit=False)
    return mol




_CRYSTAL_VIEW_METADATA_KEEP_KEYS = (
    "crystal_structure", "crystal_summary", "crystal_unit_cell", "view_center_key", "view_center_xyz", "file_path",
    "settings_scope", "structure_settings", "settings_dirty_categories", "crystal_min_occupancy_filter",
    "crystal_disorder_group_filter", "crystal_disorder_group_filters", "crystal_disorder_include_ungrouped",
    "crystal_disorder_assembly_filter", "crystal_disorder_assembly_filters", "crystal_disorder_include_unassembled",
    "crystal_disorder_assembly_choices", "crystal_disorder_display_model", "crystal_disorder_unresolved_assemblies",
    "crystal_major_occupancy_only", "crystal_show_hidden_disorder_parts", "crystal_selected_disorder_component",
    "cif_roundtrip_metadata", "crystal_disorder_components", "display_geometry_cache_source_id", "structure_revision",
    "geometry_revision", "edit_revision", "crystal_figure_state", "_crystal_figure_undo", "_crystal_figure_redo",
    "crystal_scene_path", "crystal_scene_camera", "crystal_scene_export", "crystal_scene_view",
    "crystal_scene_source_path", "crystal_scene_issues", "camera_projection_mode", "crystal_external_fields", "crystal_analysis_layers",
)

def _copy_keep_metadata(old_mol: Molecule, new_mol: Molecule) -> None:
    keep = {key: old_mol.metadata.get(key) for key in _CRYSTAL_VIEW_METADATA_KEEP_KEYS}
    old_mol.name = new_mol.name
    old_mol.atoms = new_mol.atoms
    old_mol.bonds = new_mol.bonds
    old_mol.source_format = "cif"
    old_mol.read_only = True
    old_mol.comment = new_mol.comment
    old_mol.metadata = new_mol.metadata
    for key, value in keep.items():
        if value is not None:
            old_mol.metadata[key] = value
    old_mol.modified = False
    annotate_document_kind(old_mol, DocumentKind.CRYSTAL)

def apply_crystal_view_to_molecule(mol: Molecule, mode: str, *, color_by_molecule: bool | None = None) -> None:
    crystal = mol.metadata.get("crystal_structure")
    if not isinstance(crystal, CrystalStructure):
        raise ValueError("現在の構造にはCrystalStructure情報がありません。")
    if color_by_molecule is None:
        color_by_molecule = bool(mol.metadata.get("crystal_color_by_molecule", False))
    new_mol = build_display_molecule(crystal, mode, color_by_molecule=bool(color_by_molecule))
    _copy_keep_metadata(mol, new_mol)

def build_selected_complete_molecules(
    source: Molecule,
    selected_indices: Sequence[int],
    *,
    color_by_molecule: bool = False,
) -> Molecule:
    crystal = source.metadata.get("crystal_structure")
    if not isinstance(crystal, CrystalStructure):
        raise ValueError("現在の構造にはCrystalStructure情報がありません。")
    seed_records = _source_seed_records(source, selected_indices)
    if not seed_records:
        raise ValueError("分子全体表示の基準になる原子を選択してください。")
    seed_records = anchor_seed_records(crystal, seed_records)
    selected, molecule_ranges, diagnostics, selected_bonds = _selected_component_instances_bounded(crystal, seed_records)
    display_ranges = _source_display_ranges(source, seed_records)
    return _crystal_molecule_from_instances(
        crystal,
        selected,
        mode="selected_complete_molecule",
        label="選択分子全体",
        color_by_molecule=bool(color_by_molecule),
        ranges=display_ranges,
        extra_metadata={
            "crystal_selected_seed_records": seed_records,
            "crystal_completion_diagnostics": diagnostics,
            "crystal_completed_molecule_ranges": molecule_ranges,
        },
        precomputed_bonds=selected_bonds,
    )

def apply_selected_complete_molecules_to_molecule(
    mol: Molecule,
    selected_indices: Sequence[int],
    *,
    color_by_molecule: bool | None = None,
) -> None:
    if color_by_molecule is None:
        color_by_molecule = bool(mol.metadata.get("crystal_color_by_molecule", False))
    new_mol = build_selected_complete_molecules(mol, selected_indices, color_by_molecule=bool(color_by_molecule))
    _copy_keep_metadata(mol, new_mol)

def build_selected_molecular_environment(
    source: Molecule,
    selected_indices: Sequence[int],
    *,
    radius: float = 5.0,
    color_by_molecule: bool = False,
    options=None,
) -> Molecule:
    result = _build_environment_from_molecule(source, selected_indices, radius=float(radius), options=options)
    crystal = result.request.crystal
    if not result.seed_records:
        raise ValueError("周囲表示の中心になる分子の原子を選択してください。")
    instances = list(result.instances)
    if not instances:
        raise ValueError("選択分子の周囲を生成できませんでした。")
    label = f"選択分子の周囲 {float(radius):.1f} Å"
    return _crystal_molecule_from_instances(
        crystal,
        instances,
        mode="selected_environment",
        label=label,
        color_by_molecule=bool(color_by_molecule),
        ranges=result.cell_ranges,
        extra_metadata=result.metadata,
        instance_display_shifts=result.display_shifts,
        options=options,
    )

def apply_selected_environment_to_molecule(
    mol: Molecule,
    selected_indices: Sequence[int],
    *,
    radius: float = 5.0,
    color_by_molecule: bool | None = None,
) -> None:
    if color_by_molecule is None:
        color_by_molecule = bool(mol.metadata.get("crystal_color_by_molecule", False))
    new_mol = build_selected_molecular_environment(
        mol,
        selected_indices,
        radius=float(radius),
        color_by_molecule=bool(color_by_molecule),
    )
    _copy_keep_metadata(mol, new_mol)

def extract_atoms_as_molecule(source: Molecule, indices: Sequence[int], name: str = "crystal_extract.xyz") -> Molecule:
    index_set = {int(i) for i in indices if 0 <= int(i) < len(source.atoms)}
    ordered = sorted(index_set)
    mapping = {old: new for new, old in enumerate(ordered)}
    atoms = [Atom(source.atoms[i].symbol, source.atoms[i].x, source.atoms[i].y, source.atoms[i].z, source.atoms[i].charge) for i in ordered]
    bonds: List[Bond] = []
    for bond in source.bonds:
        if bond.i in mapping and bond.j in mapping:
            bonds.append(Bond(mapping[bond.i], mapping[bond.j], bond.order, provenance=bond.provenance))
    crystal = source.metadata.get("crystal_structure")
    metadata = {"editable_copy": True, "editable_copy_of_document_kind": "crystal"}
    if isinstance(crystal, CrystalStructure):
        from molecule_editor.crystal.figure_state import display_instance_ids

        identities = display_instance_ids(source)
        metadata["editable_copy_of_source_path"] = crystal.path
        metadata["crystal_extraction_origin"] = {
            "path": crystal.path, "source_sha256": crystal.metadata.get("cif_source_sha256"),
            "data_block": crystal.metadata.get("data_block"), "instances": [identities[index] for index in ordered],
        }
    mol = Molecule(name=name, path="", atoms=atoms, bonds=bonds, source_format="xyz", comment="extracted from CIF", modified=True, metadata=metadata)
    return mol

def _interaction_component_edges(mol: Molecule, interactions: Sequence[Dict[str, Any]]) -> dict[int, set[int]]:
    comps = mol.metadata.get("crystal_component_ids") or connected_components(len(mol.atoms), mol.bonds)
    graph: dict[int, set[int]] = {}
    for item in interactions:
        atom_ids: list[int] = []
        atoms = item.get("atoms") or ()
        try:
            atom_ids.extend(int(x) for x in atoms if 0 <= int(x) < len(comps))
        except Exception:
            pass
        if not atom_ids and item.get("rings"):
            try:
                r0, r1 = item.get("rings")
                if r0 and r1:
                    atom_ids.extend([int(r0[0]), int(r1[0])])
            except Exception:
                pass
        if len(atom_ids) < 2:
            continue
        c0 = int(comps[atom_ids[0]])
        for atom_id in atom_ids[1:]:
            c1 = int(comps[int(atom_id)])
            if c0 == c1:
                continue
            graph.setdefault(c0, set()).add(c1)
            graph.setdefault(c1, set()).add(c0)
    return graph

def build_interaction_grown_environment(
    source: Molecule,
    selected_indices: Sequence[int],
    *,
    radius: float = 8.0,
    generations: int = 1,
    interaction_types: Optional[set[str]] = None,
    color_by_molecule: bool = False,
    options=None,
) -> Molecule:
    """Grow the display to molecules connected by selected intermolecular contacts.

    The operation works on a temporary molecular environment generated from the
    source CrystalStructure; the source CIF remains unchanged.
    """
    env_result = _build_environment_from_molecule(
        source,
        selected_indices,
        radius=float(radius),
        extra_metadata={"crystal_interaction_grow_radius": float(radius)},
        options=options,
    )
    crystal = env_result.request.crystal
    seed_records = list(env_result.seed_records)
    if not seed_records:
        raise ValueError("相互作用ネットワークを展開する中心分子の原子を選択してください。")
    instances = list(env_result.instances)
    if not instances:
        raise ValueError("中心分子周囲の表示を生成できませんでした。")
    env = _crystal_molecule_from_instances(
        crystal,
        instances,
        mode="interaction_environment",
        label=f"相互作用探索範囲 {float(radius):.1f} Å",
        color_by_molecule=bool(color_by_molecule),
        ranges=env_result.cell_ranges,
        extra_metadata=env_result.metadata,
        instance_display_shifts=env_result.display_shifts,
        options=options,
    )
    from molecule_editor.crystal.analysis import analyze_interactions
    from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress

    allowed = {str(t) for t in interaction_types} if interaction_types else None
    report_parser_progress(options, "crystal_contact_search", current=0, total=0)
    check_parser_cancelled(options, phase="crystal_contact_search")
    interactions = analyze_interactions(
        env,
        include_hbonds=allowed is None or "hbond" in allowed,
        include_short_contacts=allowed is None or "short_contact" in allowed,
        include_halogen=allowed is None or "halogen_bond" in allowed,
        include_pi=allowed is None or "pi_pi" in allowed,
        include_ch_pi=allowed is None or "ch_pi" in allowed,
        options=options,
        criteria=(source.metadata.get("crystal_figure_state") or {}).get("contact_criteria"),
    )
    check_parser_cancelled(options, phase="crystal_contact_growth")
    seed_indices = _environment_seed_indices(instances, seed_records)
    comps = env.metadata.get("crystal_component_ids") or connected_components(len(env.atoms), env.bonds)
    grow = _grow_components_by_interactions(comps, interactions, seed_indices, generations=int(generations))
    if not grow.seed_components:
        raise ValueError("中心分子を相互作用探索範囲内で特定できませんでした。")
    depth = max(1, int(generations))
    selected_atom_indices = list(grow.selected_atom_indices)
    selected_instances = [instances[i] for i in selected_atom_indices]
    out = _crystal_molecule_from_instances(
        crystal,
        selected_instances,
        mode="interaction_grow",
        label=f"接触に基づく展開 {depth}世代 / {float(radius):.1f} Å",
        color_by_molecule=bool(color_by_molecule),
        ranges=_ranges_for_instances(selected_instances),
        precomputed_bonds=_subset_bonds(env.bonds, selected_atom_indices),
        extra_metadata={
            **dict(env_result.metadata),
            "crystal_selected_seed_records": seed_records,
            "crystal_interaction_grow_radius": float(radius),
            "crystal_interaction_grow_generations": depth,
            "crystal_interaction_grow_types": sorted(allowed) if allowed is not None else [],
        },
    )
    return out

def apply_interaction_grown_environment_to_molecule(
    mol: Molecule,
    selected_indices: Sequence[int],
    *,
    radius: float = 8.0,
    generations: int = 1,
    interaction_types: Optional[set[str]] = None,
    color_by_molecule: bool | None = None,
) -> None:
    if color_by_molecule is None:
        color_by_molecule = bool(mol.metadata.get("crystal_color_by_molecule", False))
    new_mol = build_interaction_grown_environment(
        mol,
        selected_indices,
        radius=float(radius),
        generations=int(generations),
        interaction_types=interaction_types,
        color_by_molecule=bool(color_by_molecule),
    )
    _copy_keep_metadata(mol, new_mol)
