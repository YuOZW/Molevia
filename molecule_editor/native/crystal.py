from __future__ import annotations

from typing import Sequence

import numpy as np

from molecule_editor.core.models import Bond
from molecule_editor.native import native_module, record_native_call


def connected_components_native(n_atoms: int, bonds: Sequence[Bond]) -> list[int] | None:
    native = native_module()
    if native is None:
        record_native_call("connected_components", "fallback")
        return None
    pairs = np.asarray([(int(b.i), int(b.j)) for b in bonds], dtype=np.int64).reshape((-1, 2))
    try:
        result = [int(x) for x in native.connected_components(int(n_atoms), pairs).tolist()]
    except Exception:
        record_native_call("connected_components", "error_fallback")
        return None
    record_native_call("connected_components", "native")
    return result


def component_indices_from_seeds_native(component_ids: Sequence[int], seed_indices: Sequence[int]) -> list[int] | None:
    native = native_module()
    if native is None:
        record_native_call("component_indices_from_seeds", "fallback")
        return None
    comps = np.asarray(component_ids, dtype=np.int64)
    seeds = np.asarray(seed_indices, dtype=np.int64)
    try:
        result = [int(x) for x in native.component_indices_from_seeds(comps, seeds).tolist()]
    except Exception:
        record_native_call("component_indices_from_seeds", "error_fallback")
        return None
    record_native_call("component_indices_from_seeds", "native")
    return result


def component_indices_for_component_ids_native(component_ids: Sequence[int], selected_component_ids: Sequence[int]) -> list[int] | None:
    native = native_module()
    if native is None:
        record_native_call("component_indices_for_component_ids", "fallback")
        return None
    comps = np.asarray(component_ids, dtype=np.int64)
    selected = np.asarray(sorted({int(x) for x in selected_component_ids}), dtype=np.int64)
    try:
        result = [int(x) for x in native.component_indices_for_component_ids(comps, selected).tolist()]
    except Exception:
        record_native_call("component_indices_for_component_ids", "error_fallback")
        return None
    record_native_call("component_indices_for_component_ids", "native")
    return result


def _encode_optional_ids(values: Sequence[object]) -> np.ndarray:
    ids: list[int] = []
    mapping: dict[str, int] = {}
    for value in values:
        text = str(value or "").strip()
        if not text:
            ids.append(0)
            continue
        idx = mapping.setdefault(text, len(mapping) + 1)
        ids.append(int(idx))
    return np.asarray(ids, dtype=np.int64)


def infer_covalent_display_bonds_native(
    positions: object,
    radii: Sequence[float],
    elements: Sequence[str],
    disorder_assemblies: Sequence[object],
    disorder_groups: Sequence[object],
    excluded_pairs: Sequence[tuple[int, int]] = (),
    *,
    max_cutoff: float = 2.35,
    min_distance: float = 0.25,
) -> list[tuple[int, int]] | None:
    native = native_module()
    if native is None:
        record_native_call("infer_covalent_display_bonds", "fallback")
        return None
    pos = np.asarray(positions, dtype=np.float64)
    rad = np.asarray(radii, dtype=np.float64)
    hydrogen = np.asarray([1 if str(el).upper() == "H" else 0 for el in elements], dtype=np.int64)
    assembly_ids = _encode_optional_ids(disorder_assemblies)
    group_ids = _encode_optional_ids(disorder_groups)
    excluded = np.asarray([(int(i), int(j)) for i, j in excluded_pairs], dtype=np.int64).reshape((-1, 2))
    try:
        pairs = native.infer_covalent_display_bonds(
            pos,
            rad,
            hydrogen,
            assembly_ids,
            group_ids,
            excluded,
            float(max_cutoff),
            float(min_distance),
        )
    except Exception:
        record_native_call("infer_covalent_display_bonds", "error_fallback")
        return None
    record_native_call("infer_covalent_display_bonds", "native")
    return [(int(i), int(j)) for i, j in np.asarray(pairs, dtype=np.int64).reshape((-1, 2))]
