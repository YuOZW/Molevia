from __future__ import annotations

from typing import Any


def set_cell_array_from_legacy(cell_array: Any, n_cells: int, legacy_ids: Any) -> None:
    """Populate a vtkCellArray from legacy-format connectivity safely.

    VTK 9.6 deprecates ``vtkCellArray.SetCells`` for legacy-format cell
    arrays.  Molevia still builds some connectivity arrays in the compact
    legacy format ``[npts, id0, id1, ...]`` because that path is fast and
    easy to vectorize with NumPy.  Prefer ``ImportLegacyFormat`` when
    available, while retaining a fallback for older VTK releases.
    """
    if n_cells <= 0:
        return
    import_legacy = getattr(cell_array, "ImportLegacyFormat", None)
    if callable(import_legacy):
        import_legacy(legacy_ids)
        return
    # Older VTK fallback.  This branch is intentionally kept for compatibility
    # with VTK versions that predate ImportLegacyFormat.
    cell_array.SetCells(n_cells, legacy_ids)
