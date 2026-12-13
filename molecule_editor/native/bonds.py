from __future__ import annotations

from typing import Any, Sequence

from molecule_editor.native import native_module, record_native_call
from molecule_editor.utils.lazy_numpy import np


def infer_molecule_bonds_native(
    positions: Any,
    covalent_radii: Sequence[float],
    *,
    max_cutoff: float,
    scale: float,
    margin: float,
    min_distance: float,
) -> list[tuple[int, int]] | None:
    """Return covalent bond candidate pairs from the optional C++ kernel.

    This is intentionally narrower than ``scipy.spatial.cKDTree``: Molevia only
    needs radius-limited covalent-bond pair enumeration.  If the native module is
    not available, is disabled, or is an older build without this kernel, callers
    receive ``None`` and can fall back to the existing Python/SciPy paths.
    """

    native = native_module()
    kernel = getattr(native, "infer_molecule_bonds", None) if native is not None else None
    if not callable(kernel):
        record_native_call("infer_molecule_bonds", "fallback")
        return None
    try:
        result = kernel(
            np.asarray(positions, dtype=np.float64).reshape((-1, 3)),
            np.asarray(covalent_radii, dtype=np.float64).reshape((-1,)),
            float(max_cutoff),
            float(scale),
            float(margin),
            float(min_distance),
        )
    except Exception:
        record_native_call("infer_molecule_bonds", "error_fallback")
        return None
    record_native_call("infer_molecule_bonds", "native")
    return [(int(i), int(j)) for i, j in np.asarray(result, dtype=np.int64).reshape((-1, 2))]
