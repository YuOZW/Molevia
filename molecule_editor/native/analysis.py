from __future__ import annotations

from typing import Any

import numpy as np

from molecule_editor.native import native_module, record_native_call


def _pair_array(pairs: Any) -> np.ndarray:
    arr = np.asarray(sorted(pairs) if isinstance(pairs, set) else pairs, dtype=np.int64)
    return arr.reshape((-1, 2))


def short_contacts_native(
    positions: Any,
    vdw_radii: Any,
    bonded_pairs: Any,
    one_three_pairs: Any,
    tolerance: float,
    max_results: int,
) -> np.ndarray | None:
    native = native_module()
    if native is None:
        record_native_call("short_contacts", "fallback")
        return None
    try:
        result = native.short_contacts(
            np.asarray(positions, dtype=np.float64),
            np.asarray(vdw_radii, dtype=np.float64),
            _pair_array(bonded_pairs),
            _pair_array(one_three_pairs),
            float(tolerance),
            int(max_results),
        )
    except Exception:
        record_native_call("short_contacts", "error_fallback")
        return None
    record_native_call("short_contacts", "native")
    return result


def hydrogen_bonds_native(
    positions: Any,
    donor_h_pairs: Any,
    acceptor_indices: Any,
    bonded_pairs: Any,
    component_ids: Any,
    max_results: int,
) -> np.ndarray | None:
    native = native_module()
    if native is None:
        record_native_call("hydrogen_bonds", "fallback")
        return None
    try:
        result = native.hydrogen_bonds(
            np.asarray(positions, dtype=np.float64),
            np.asarray(donor_h_pairs, dtype=np.int64).reshape((-1, 2)),
            np.asarray(acceptor_indices, dtype=np.int64).reshape((-1,)),
            _pair_array(bonded_pairs),
            np.asarray(component_ids, dtype=np.int64).reshape((-1,)),
            int(max_results),
        )
    except Exception:
        record_native_call("hydrogen_bonds", "error_fallback")
        return None
    record_native_call("hydrogen_bonds", "native")
    return result


def halogen_bonds_native(
    positions: Any,
    donor_x_pairs: Any,
    acceptor_indices: Any,
    vdw_radii: Any,
    bonded_pairs: Any,
    max_results: int,
) -> np.ndarray | None:
    native = native_module()
    if native is None:
        record_native_call("halogen_bonds", "fallback")
        return None
    try:
        result = native.halogen_bonds(
            np.asarray(positions, dtype=np.float64),
            np.asarray(donor_x_pairs, dtype=np.int64).reshape((-1, 2)),
            np.asarray(acceptor_indices, dtype=np.int64).reshape((-1,)),
            np.asarray(vdw_radii, dtype=np.float64).reshape((-1,)),
            _pair_array(bonded_pairs),
            int(max_results),
        )
    except Exception:
        record_native_call("halogen_bonds", "error_fallback")
        return None
    record_native_call("halogen_bonds", "native")
    return result
