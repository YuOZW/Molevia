from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from molecule_editor.crystal.analysis import vdw_radius
from molecule_editor.core.models import Molecule


@dataclass(frozen=True)
class VoidSurfaceOptions:
    probe_radius: float = 1.2
    grid_resolution: int = 28
    isovalue: float = 0.5

    def clipped(self) -> "VoidSurfaceOptions":
        return VoidSurfaceOptions(
            probe_radius=float(np.clip(self.probe_radius, 0.0, 5.0)),
            grid_resolution=int(np.clip(int(self.grid_resolution), 12, 64)),
            isovalue=float(self.isovalue),
        )


def options_from_metadata(metadata: dict[str, Any]) -> VoidSurfaceOptions:
    return VoidSurfaceOptions(
        probe_radius=float(metadata.get("crystal_void_probe_radius", 1.2) or 1.2),
        grid_resolution=int(metadata.get("crystal_void_grid", 28) or 28),
    ).clipped()


def estimate_void_fraction(mol: Molecule, options: VoidSurfaceOptions | None = None) -> dict[str, Any]:
    opts = (options or VoidSurfaceOptions()).clipped()
    cell_md = mol.metadata.get("crystal_unit_cell") or {}
    matrix = np.asarray(cell_md.get("frac_to_cart") or [], dtype=np.float64)
    records = mol.metadata.get("crystal_instances") or []
    if matrix.shape != (3, 3) or not records:
        return {"available": False, "message": "crystal unit-cell metadata is missing"}

    n = int(opts.grid_resolution)
    axes = [np.linspace(0.0, 1.0, n, endpoint=False) + 0.5 / n for _ in range(3)]
    grid_frac = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
    grid_cart = grid_frac @ matrix
    occupied = np.zeros(len(grid_cart), dtype=bool)
    atom_fracs: list[np.ndarray] = []
    radii: list[float] = []
    for atom, rec in zip(mol.atoms, records):
        try:
            atom_fracs.append(np.asarray(rec.get("frac"), dtype=np.float64) % 1.0)
            radii.append(vdw_radius(atom.symbol) + float(opts.probe_radius))
        except Exception:
            continue
    if not atom_fracs:
        return {"available": False, "message": "no fractional atom coordinates"}
    atom_frac_arr = np.asarray(atom_fracs, dtype=np.float64)
    # Minimal-image check in fractional space then transform to Cartesian.  This
    # is approximate for very skewed cells but stable for fast UI estimation.
    for afrac, radius in zip(atom_frac_arr, radii):
        dfrac = grid_frac - afrac[None, :]
        dfrac -= np.round(dfrac)
        dcart = dfrac @ matrix
        occupied |= np.einsum("ij,ij->i", dcart, dcart) <= radius * radius
    total = int(len(occupied))
    occupied_count = int(occupied.sum())
    void_count = total - occupied_count
    return {
        "available": True,
        "probe_radius": opts.probe_radius,
        "grid_resolution": n,
        "total_voxels": total,
        "occupied_voxels": occupied_count,
        "void_voxels": void_count,
        "void_fraction": float(void_count / max(total, 1)),
    }
