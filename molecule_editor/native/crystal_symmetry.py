from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from molecule_editor.native import native_module, record_native_call


def expand_asu_images_native(
    frac_positions: Any,
    rotations: Any,
    translations: Any,
    ranges: Sequence[Sequence[int]],
    frac_to_cart: Any,
    covalent_radii: Any,
    is_hydrogen: Any,
    element_ids: Any,
    *,
    deduplicate: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    """Expand ASU images with the optional C++ symmetry kernel.

    Returns ``(site_indices, symop_indices, cell_shifts, display_shifts, fracs)``
    or ``None`` when native acceleration is unavailable or fails.  The Python
    caller remains responsible for recreating ``CrystalAtomInstance`` objects and
    for preserving all CIF metadata.
    """

    native = native_module()
    if native is None:
        record_native_call("expand_asu_images", "fallback")
        return None
    kernel = getattr(native, "expand_asu_images", None)
    if not callable(kernel):
        record_native_call("expand_asu_images", "fallback")
        return None
    try:
        result = kernel(
            np.asarray(frac_positions, dtype=np.float64).reshape((-1, 3)),
            np.asarray(rotations, dtype=np.float64).reshape((-1, 3, 3)),
            np.asarray(translations, dtype=np.float64).reshape((-1, 3)),
            np.asarray(ranges, dtype=np.int64).reshape((3, 2)),
            np.asarray(frac_to_cart, dtype=np.float64).reshape((3, 3)),
            np.asarray(covalent_radii, dtype=np.float64).reshape((-1,)),
            np.asarray(is_hydrogen, dtype=np.int64).reshape((-1,)),
            np.asarray(element_ids, dtype=np.int64).reshape((-1,)),
            bool(deduplicate),
        )
    except Exception:
        record_native_call("expand_asu_images", "error_fallback")
        return None
    record_native_call("expand_asu_images", "native")
    site_indices, symop_indices, cell_shifts, display_shifts, fracs = result
    return (
        np.asarray(site_indices, dtype=np.int64).reshape((-1,)),
        np.asarray(symop_indices, dtype=np.int64).reshape((-1,)),
        np.asarray(cell_shifts, dtype=np.int64).reshape((-1, 3)),
        np.asarray(display_shifts, dtype=np.int64).reshape((-1, 3)),
        np.asarray(fracs, dtype=np.float64).reshape((-1, 3)),
    )
