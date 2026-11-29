from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from math import ceil
from typing import List, Sequence

import numpy as np

from molecule_editor.config.constants import MAX_ATOMS
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalStructure

_FALLBACK_COVALENT_RADII = {
    "H": 0.31, "B": 0.85, "C": 0.76, "N": 0.71, "O": 0.66, "F": 0.57,
    "Si": 1.11, "P": 1.07, "S": 1.05, "Cl": 1.02, "Br": 1.20, "I": 1.39,
}


def _ckdtree(points):  # noqa: ANN001, ANN202
    from scipy.spatial import cKDTree

    return cKDTree(points)


def _radius(symbol: str) -> float:
    return float(_FALLBACK_COVALENT_RADII.get(str(symbol), 0.77))


def _component_edges(crystal: CrystalStructure, raw: np.ndarray) -> list[list[int]]:
    n = int(raw.shape[0])
    adj: list[list[int]] = [[] for _ in range(n)]
    if n < 2:
        return adj
    for i in range(n):
        for j in range(i + 1, n):
            delta = raw[j] - raw[i]
            delta -= np.round(delta)
            dist = float(np.linalg.norm(crystal.cell.frac_to_cartesian(delta)))
            scale = 1.16 if "H" in {crystal.sites_asym[i].element, crystal.sites_asym[j].element} else 1.22
            cutoff = scale * (_radius(crystal.sites_asym[i].element) + _radius(crystal.sites_asym[j].element)) + 0.08
            if 0.25 <= dist <= cutoff:
                adj[i].append(j)
                adj[j].append(i)
    return adj


def _unwrap_asu_components(crystal: CrystalStructure, raw: np.ndarray, display_shift: tuple[int, int, int]) -> tuple[np.ndarray, list[tuple[int, int, int]]]:
    n = int(raw.shape[0])
    if n == 0:
        return raw.reshape(0, 3), []
    adj = _component_edges(crystal, raw)
    out = np.asarray(raw, dtype=np.float64).copy()
    cell_shifts: list[tuple[int, int, int]] = [(0, 0, 0)] * n
    display = np.asarray(display_shift, dtype=np.int64)
    seen: set[int] = set()
    for start in range(n):
        if start in seen:
            continue
        seen.add(start)
        component = [start]
        q: deque[int] = deque([start])
        out[start] = raw[start]
        while q:
            i = q.popleft()
            for j in adj[i]:
                if j in seen:
                    continue
                delta = raw[j] - raw[i]
                delta -= np.round(delta)
                out[j] = out[i] + delta
                seen.add(j)
                component.append(j)
                q.append(j)
        comp_min = np.floor(np.min(out[component], axis=0)).astype(np.int64)
        shift = display - comp_min
        out[component] += shift.astype(np.float64)
        for idx in component:
            cell_shifts[idx] = tuple(int(x) for x in np.rint(out[idx] - raw[idx]))
    return out, cell_shifts


def ranges_for_packing_mode(mode: str) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]]:
    if mode == "packing_3x3x3":
        return ((0, 3), (0, 3), (0, 3))
    if mode == "packing_2x2x2":
        return ((0, 2), (0, 2), (0, 2))
    return ((0, 1), (0, 1), (0, 1))


def cell_padding_for_radius(crystal: CrystalStructure, radius: float) -> int:
    try:
        vecs = np.asarray(crystal.cell.frac_to_cart, dtype=np.float64)
        lengths = np.linalg.norm(vecs, axis=1)
        min_len = float(np.min(lengths[lengths > 1.0e-9]))
    except Exception:
        min_len = 5.0
    if not np.isfinite(min_len) or min_len <= 1.0e-9:
        min_len = 5.0
    return max(1, min(5, int(ceil(max(0.0, float(radius)) / min_len)) + 1))


def _site_instance(
    crystal: CrystalStructure,
    *,
    site_idx: int,
    sym_idx: int,
    cell_shift: tuple[int, int, int],
    frac: np.ndarray,
    assembly_shift: tuple[int, int, int] | None = None,
) -> CrystalAtomInstance:
    site = crystal.sites_asym[int(site_idx)]
    return CrystalAtomInstance(
        site_index=int(site_idx),
        symop_index=int(sym_idx),
        cell_shift=tuple(int(x) for x in cell_shift),
        frac=np.asarray(frac, dtype=np.float64),
        cart=crystal.cell.frac_to_cartesian(frac),
        element=site.element,
        label=site.label,
        occupancy=site.occupancy,
        disorder_assembly=site.disorder_assembly,
        disorder_group=site.disorder_group,
        uiso=site.uiso,
        uij=site.uij,
        disorder_assembly_shift=assembly_shift,
    )


def _image_key(crystal: CrystalStructure, fracs: np.ndarray) -> tuple:
    # Deduplicate special-position symmetry images by the complete ASU image,
    # not by individual folded atoms.  This keeps molecule-like ASU images intact
    # while suppressing exact symmetry duplicates.
    rounded = []
    for site_idx, frac in enumerate(fracs):
        rounded.append((site_idx, tuple(np.round(np.asarray(frac, dtype=np.float64), 5))))
    return tuple(rounded)


def _asu_image_fracs(crystal: CrystalStructure, sym_idx: int, display_shift: tuple[int, int, int]) -> tuple[np.ndarray, list[tuple[int, int, int]]]:
    op = crystal.symmetry_ops[int(sym_idx)]
    raw = np.asarray([op.apply(site.frac) for site in crystal.sites_asym], dtype=np.float64)
    if raw.size == 0:
        return raw.reshape(0, 3), []
    # Apply the symmetry operation, then unwrap only covalently connected ASU
    # components.  This restores molecules split across a cell boundary without
    # dragging unrelated ASU fragments toward the first atom.
    return _unwrap_asu_components(crystal, raw, display_shift)


@dataclass(frozen=True)
class AsuImage:
    symop_index: int
    display_shift: tuple[int, int, int]
    anchor_shift: tuple[int, int, int]
    instances: tuple[CrystalAtomInstance, ...]

    @property
    def atom_count(self) -> int:
        return len(self.instances)


def _deduplicate_site_images(images: Sequence[AsuImage]) -> list[AsuImage]:
    """Keep each source site once at a position, including partial ASU overlaps."""
    seen: set[tuple] = set()
    result: list[AsuImage] = []
    for image in images:
        retained = []
        for inst in image.instances:
            key = (inst.site_index, tuple(np.round(inst.frac, 5)))
            if key in seen:
                continue
            seen.add(key)
            retained.append(inst)
        if retained:
            result.append(AsuImage(image.symop_index, image.display_shift, image.anchor_shift, tuple(retained)))
    return result



def _generate_asu_images_native(
    crystal: CrystalStructure,
    ranges: tuple[tuple[int, int], tuple[int, int], tuple[int, int]],
    *,
    deduplicate: bool,
) -> list[AsuImage] | None:
    try:
        from molecule_editor.native.crystal_symmetry import expand_asu_images_native

        frac_positions = np.asarray([site.frac for site in crystal.sites_asym], dtype=np.float64).reshape((-1, 3))
        rotations = np.asarray([op.rotation for op in crystal.symmetry_ops], dtype=np.float64).reshape((-1, 3, 3))
        translations = np.asarray([op.translation for op in crystal.symmetry_ops], dtype=np.float64).reshape((-1, 3))
        covalent_radii = np.asarray([_radius(site.element) for site in crystal.sites_asym], dtype=np.float64)
        is_hydrogen = np.asarray([1 if str(site.element).upper() == "H" else 0 for site in crystal.sites_asym], dtype=np.int64)
        # The kernel uses these IDs only to compare images. Source-site IDs
        # preserve distinct sites when symmetry exchanges identical elements.
        site_ids = np.arange(len(crystal.sites_asym), dtype=np.int64)
        result = expand_asu_images_native(
            frac_positions,
            rotations,
            translations,
            ranges,
            crystal.cell.frac_to_cart,
            covalent_radii,
            is_hydrogen,
            site_ids,
            deduplicate=bool(deduplicate),
        )
    except Exception:
        return None
    if result is None:
        return None
    site_indices, symop_indices, cell_shifts, display_shifts, fracs = result
    n_sites = len(crystal.sites_asym)
    if n_sites == 0:
        return []
    if len(site_indices) % n_sites != 0:
        return None
    images: list[AsuImage] = []
    for start in range(0, len(site_indices), n_sites):
        end = start + n_sites
        if end > len(site_indices):
            return None
        sym_idx = int(symop_indices[start]) if len(symop_indices) else 0
        display_shift_arr = display_shifts[start] if len(display_shifts) else np.asarray((0, 0, 0), dtype=np.int64)
        display_shift = tuple(int(x) for x in display_shift_arr)
        image_instances = []
        for offset in range(n_sites):
            row = start + offset
            site_idx = int(site_indices[row])
            if not (0 <= site_idx < n_sites):
                return None
            image_instances.append(
                _site_instance(
                    crystal,
                    site_idx=site_idx,
                    sym_idx=int(symop_indices[row]),
                    cell_shift=tuple(int(x) for x in np.rint(
                        fracs[row] - crystal.symmetry_ops[int(symop_indices[row])].apply(crystal.sites_asym[site_idx].frac)
                    )),
                    frac=np.asarray(fracs[row], dtype=np.float64),
                    assembly_shift=display_shift,
                )
            )
        anchor_shift = tuple(int(x) for x in cell_shifts[start]) if len(cell_shifts) else display_shift
        images.append(AsuImage(sym_idx, display_shift, anchor_shift, tuple(image_instances)))
    return _deduplicate_site_images(images) if deduplicate else images


def generate_asu_images(
    crystal: CrystalStructure,
    ranges: tuple[tuple[int, int], tuple[int, int], tuple[int, int]],
    *,
    deduplicate: bool = True,
) -> list[AsuImage]:
    native_images = _generate_asu_images_native(crystal, ranges, deduplicate=deduplicate)
    if native_images is not None:
        return native_images
    images: list[AsuImage] = []
    seen: set[tuple] = set()
    for ia in range(int(ranges[0][0]), int(ranges[0][1])):
        for ib in range(int(ranges[1][0]), int(ranges[1][1])):
            for ic in range(int(ranges[2][0]), int(ranges[2][1])):
                display_shift = (int(ia), int(ib), int(ic))
                for sym_idx, _op in enumerate(crystal.symmetry_ops):
                    fracs, cell_shifts = _asu_image_fracs(crystal, int(sym_idx), display_shift)
                    key = _image_key(crystal, fracs) if deduplicate else (int(sym_idx), display_shift)
                    if key in seen:
                        continue
                    seen.add(key)
                    instances = tuple(
                        _site_instance(crystal, site_idx=site_idx, sym_idx=int(sym_idx), cell_shift=cell_shifts[site_idx] if site_idx < len(cell_shifts) else display_shift, frac=frac, assembly_shift=display_shift)
                        for site_idx, frac in enumerate(fracs)
                    )
                    images.append(AsuImage(int(sym_idx), display_shift, cell_shifts[0] if cell_shifts else display_shift, instances))
    return _deduplicate_site_images(images) if deduplicate else images


def flatten_images(images: Sequence[AsuImage]) -> tuple[list[CrystalAtomInstance], list[tuple[int, int, int]]]:
    instances: list[CrystalAtomInstance] = []
    display_shifts: list[tuple[int, int, int]] = []
    for image in images:
        instances.extend(image.instances)
        display_shifts.extend([tuple(image.display_shift)] * len(image.instances))
    return instances, display_shifts


def ranges_around_shift(center_shift: tuple[int, int, int], padding: int) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]]:
    p = max(0, int(padding))
    ca, cb, cc = (int(center_shift[0]), int(center_shift[1]), int(center_shift[2]))
    return ((ca - p, ca + p + 1), (cb - p, cb + p + 1), (cc - p, cc + p + 1))


def filter_images_within_radius(
    images: Sequence[AsuImage],
    seed_positions: np.ndarray,
    radius: float,
    *,
    max_atoms: int = MAX_ATOMS,
) -> list[AsuImage]:
    if not images:
        return []
    seeds = np.asarray(seed_positions, dtype=np.float64)
    if seeds.ndim != 2 or seeds.shape[1] != 3 or seeds.size == 0:
        return []
    tree = _ckdtree(seeds)
    selected: list[AsuImage] = []
    total_atoms = 0
    limit = max(0.0, float(radius))
    for image in images:
        if not image.instances:
            continue
        positions = np.asarray([inst.cart for inst in image.instances], dtype=np.float64)
        if positions.size == 0:
            continue
        dists, _ = tree.query(positions, k=1)
        if np.size(dists) and float(np.min(dists)) <= limit:
            selected.append(image)
            total_atoms += int(image.atom_count)
            if total_atoms > int(max_atoms):
                raise ValueError(f"周囲表示が {total_atoms:,} 原子を超えました。表示半径を小さくしてください。")
    return selected
