from __future__ import annotations

from typing import Any

import numpy as np

from molecule_editor.native import native_module, record_native_call


def build_bond_geometry_native(
    positions: Any,
    bond_pairs: Any,
    bond_orders: Any,
    *,
    display_mode: str,
    explicit_orders: bool,
    aromatic_offsets: Any | None = None,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Return native bond-line points/cells, or ``None`` for Python fallback."""

    native = native_module()
    kernel = getattr(native, "build_bond_geometry", None) if native is not None else None
    if not callable(kernel):
        record_native_call("build_bond_geometry", "fallback")
        return None
    pos = np.ascontiguousarray(np.asarray(positions, dtype=np.float64).reshape((-1, 3)))
    pairs = np.ascontiguousarray(np.asarray(bond_pairs, dtype=np.int64).reshape((-1, 2)))
    orders = np.ascontiguousarray(np.asarray(bond_orders, dtype=np.int64).reshape((-1,)))
    offsets = (
        np.zeros((len(pairs), 3), dtype=np.float64)
        if aromatic_offsets is None
        else np.ascontiguousarray(np.asarray(aromatic_offsets, dtype=np.float64).reshape((-1, 3)))
    )
    if len(orders) != len(pairs) or len(offsets) != len(pairs):
        raise ValueError("bond_pairs, bond_orders, and aromatic_offsets must have matching lengths")
    try:
        points, cells = kernel(pos, pairs, orders, offsets, str(display_mode), bool(explicit_orders))
    except Exception:
        record_native_call("build_bond_geometry", "error_fallback")
        return None
    record_native_call("build_bond_geometry", "native")
    return (
        np.ascontiguousarray(np.asarray(points, dtype=np.float32).reshape((-1, 3))),
        np.ascontiguousarray(np.asarray(cells, dtype=np.int64).reshape((-1, 3))),
    )


__all__ = ["build_bond_geometry_native"]
