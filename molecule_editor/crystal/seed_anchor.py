from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from molecule_editor.crystal.models import CrystalAtomInstance, CrystalStructure


def normalized_shift(value: object) -> tuple[int, int, int]:
    try:
        seq = list(value)  # type: ignore[arg-type]
        if len(seq) >= 3:
            return (int(seq[0]), int(seq[1]), int(seq[2]))
    except Exception:
        pass
    return (0, 0, 0)


def _target_frac_from_record(crystal: CrystalStructure, record: Dict[str, Any]) -> Optional[np.ndarray]:
    if "frac" in record:
        try:
            arr = np.asarray(record.get("frac"), dtype=np.float64)
            if arr.shape[0] >= 3 and np.isfinite(arr[:3]).all():
                return arr[:3].astype(np.float64, copy=False)
        except Exception:
            pass
    if "cart" in record:
        try:
            arr = np.asarray(record.get("cart"), dtype=np.float64)
            if arr.shape[0] >= 3 and np.isfinite(arr[:3]).all():
                return crystal.cell.cart_to_fractional(arr[:3])
        except Exception:
            pass
    return None


def _anchor_shift_for_seed_record(crystal: CrystalStructure, record: Dict[str, Any]) -> tuple[int, int, int]:
    fallback = normalized_shift(record.get("anchor_cell_shift", record.get("cell_shift")))
    try:
        site_idx = int(record.get("site_index", -1))
        sym_idx = int(record.get("symop_index", -1))
    except Exception:
        return fallback
    if not (0 <= site_idx < len(crystal.sites_asym) and 0 <= sym_idx < len(crystal.symmetry_ops)):
        return fallback
    target_frac = _target_frac_from_record(crystal, record)
    if target_frac is None:
        return fallback
    try:
        raw_frac = np.asarray(crystal.symmetry_ops[sym_idx].apply(crystal.sites_asym[site_idx].frac), dtype=np.float64)
        shift = np.rint(np.asarray(target_frac, dtype=np.float64) - raw_frac).astype(np.int64)
        residual = np.asarray(target_frac, dtype=np.float64) - (raw_frac + shift.astype(np.float64))
        if np.isfinite(residual).all() and float(np.max(np.abs(residual))) < 1.0e-4:
            return (int(shift[0]), int(shift[1]), int(shift[2]))
    except Exception:
        pass
    return fallback


def anchor_seed_records(crystal: CrystalStructure, seed_records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    anchored: List[Dict[str, Any]] = []
    for record in seed_records:
        rec = dict(record)
        rec.setdefault("display_cell_shift", normalized_shift(rec.get("cell_shift")))
        rec["anchor_cell_shift"] = _anchor_shift_for_seed_record(crystal, rec)
        anchored.append(rec)
    return anchored


def seed_indices_from_records(instances: Sequence[CrystalAtomInstance], seed_records: Sequence[Dict[str, Any]]) -> List[int]:
    seed_indices: List[int] = []
    used: set[int] = set()
    positions = np.asarray([inst.cart for inst in instances], dtype=np.float64) if instances else np.zeros((0, 3), dtype=np.float64)
    for record in seed_records:
        site_idx = int(record.get("site_index", -1))
        sym_idx = int(record.get("symop_index", -1))
        shift = normalized_shift(record.get("anchor_cell_shift", record.get("cell_shift")))
        found = -1
        target_cart: Optional[np.ndarray] = None
        if "cart" in record:
            try:
                arr = np.asarray(record.get("cart"), dtype=np.float64)
                if arr.shape[0] >= 3 and np.isfinite(arr[:3]).all():
                    target_cart = arr[:3]
            except Exception:
                target_cart = None

        candidates = [int(i) for i, inst in enumerate(instances) if i not in used and int(inst.site_index) == site_idx and int(inst.symop_index) == sym_idx]
        if target_cart is not None and candidates and positions.size:
            distances = np.linalg.norm(positions[np.asarray(candidates, dtype=np.int64)] - target_cart[None, :], axis=1)
            for pos in np.argsort(distances):
                candidate = candidates[int(pos)]
                if np.isfinite(distances[int(pos)]) and float(distances[int(pos)]) < 1.0e-4:
                    found = int(candidate)
                    break
            if found < 0 and len(distances):
                candidate = candidates[int(np.argmin(distances))]
                if tuple(instances[candidate].cell_shift) == shift:
                    found = int(candidate)

        if found < 0:
            for i, inst in enumerate(instances):
                if i not in used and inst.site_index == site_idx and inst.symop_index == sym_idx and tuple(inst.cell_shift) == shift:
                    found = i
                    break
        if found < 0 and target_cart is not None and positions.size:
            try:
                same_site = np.asarray([inst.site_index == site_idx for inst in instances], dtype=bool)
                distances = np.linalg.norm(positions - target_cart[None, :], axis=1)
                candidate = int(np.argmin(np.where(same_site, distances, np.inf))) if np.any(same_site) else int(np.argmin(distances))
                if np.isfinite(distances[candidate]) and distances[candidate] < 1.0e-4 and candidate not in used:
                    found = candidate
            except Exception:
                found = -1
        if found >= 0 and found not in used:
            seed_indices.append(int(found))
            used.add(int(found))
    return seed_indices
