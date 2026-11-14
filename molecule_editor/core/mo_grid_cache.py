from __future__ import annotations

"""Cache keys and bounded storage for generated FCHK molecular-orbital grids.

The MO cache deliberately stores scalar-volume ``CubeData`` rather than VTK
actors.  Rendering state such as isovalue, colour, opacity, material and camera
is therefore independent from the expensive GTO/grid calculation.
"""

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import os
import struct
from typing import Any, Mapping

from molecule_editor.core.models import CubeData, Molecule


_GRID_OPTION_DEFAULTS: dict[str, Any] = {
    "grid_spacing": 0.35,
    "padding": 3.0,
    "max_axis_points": 72,
    "atom_limit": 350,
    "interpolation_factor": 1,
    "interpolation_enabled": None,
    "interpolation_method": "linear",
    "interpolation_grid_spacing": None,
    "interpolation_max_axis_points": None,
}


@dataclass(frozen=True)
class MoGridCacheKey:
    """Identity of one expensive molecular-orbital scalar-grid request."""

    document_id: int
    source_identity: str
    geometry_signature: str
    orbital_index: int
    spin: str
    coefficient_signature: str
    basis_revision: str
    grid_signature: str

    def as_text(self) -> str:
        return (
            f"doc={self.document_id};source={self.source_identity};geom={self.geometry_signature};"
            f"mo={self.orbital_index};spin={self.spin};coeff={self.coefficient_signature};"
            f"basis={self.basis_revision};grid={self.grid_signature}"
        )


def _source_identity(mol: Molecule) -> str:
    path = str(getattr(mol, "path", "") or "")
    if not path:
        return f"memory:{getattr(mol, 'name', '')}"
    try:
        stat = os.stat(path)
    except OSError:
        return f"path:{os.path.abspath(path)}"
    return f"path:{os.path.abspath(path)}:size={int(stat.st_size)}:mtime_ns={int(stat.st_mtime_ns)}"


def _geometry_signature(mol: Molecule) -> str:
    digest = hashlib.blake2b(digest_size=16)
    atoms = list(getattr(mol, "atoms", ()) or ())
    digest.update(struct.pack("<Q", len(atoms)))
    for atom in atoms:
        digest.update(str(getattr(atom, "symbol", "")).encode("utf-8", errors="replace"))
        digest.update(b"\0")
        digest.update(
            struct.pack(
                "<ddd",
                float(getattr(atom, "x", 0.0)),
                float(getattr(atom, "y", 0.0)),
                float(getattr(atom, "z", 0.0)),
            )
        )
    return digest.hexdigest()


def _coefficient_signature(orbital: Mapping[str, Any]) -> str:
    parts = (
        orbital.get("coefficient_field"),
        orbital.get("coeff_offset"),
        orbital.get("coeff_count"),
        orbital.get("coefficient_count"),
        orbital.get("coeff_length"),
        orbital.get("spin"),
    )
    return ":".join("" if value is None else str(value) for value in parts)


def _basis_revision(mol: Molecule) -> str:
    metadata = getattr(mol, "metadata", {}) or {}
    fchk = metadata.get("fchk") or {}
    if not isinstance(fchk, Mapping):
        return "0"
    parts = (
        fchk.get("basis_revision"),
        fchk.get("mo_coefficients_revision"),
        fchk.get("calculation_source_revision"),
        fchk.get("revision"),
    )
    return ":".join("0" if value is None else str(value) for value in parts)


def normalize_mo_grid_options(options: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return only grid-producing settings in a deterministic representation."""

    raw = dict(options or {})
    values = dict(_GRID_OPTION_DEFAULTS)
    for name in values:
        if name in raw:
            values[name] = raw[name]

    factor = max(1, int(values["interpolation_factor"] or 1))
    enabled_raw = values["interpolation_enabled"]
    enabled = bool(factor > 1 if enabled_raw is None else enabled_raw)
    spacing = float(values["grid_spacing"])
    interp_spacing = values["interpolation_grid_spacing"]
    interp_max = values["interpolation_max_axis_points"]
    return {
        "grid_spacing": float(spacing),
        "padding": float(values["padding"]),
        "max_axis_points": int(values["max_axis_points"]),
        "atom_limit": int(values["atom_limit"]),
        "interpolation_factor": factor,
        "interpolation_enabled": enabled,
        "interpolation_method": str(values["interpolation_method"] or "linear").lower(),
        "interpolation_grid_spacing": None if interp_spacing is None else float(interp_spacing),
        "interpolation_max_axis_points": None if interp_max is None else int(interp_max),
    }


def mo_grid_options_from_draw_settings(settings: Mapping[str, Any]) -> dict[str, Any]:
    """Extract the primary scalar-grid options for an interactive MO draw.

    Beta 1.3.16 removes the smoothing/interpolation UI.  Deprecated
    interpolation fields may still be present in old payloads, but they are
    deliberately ignored so they cannot alter the foreground MO grid.
    """

    values = {
        "grid_spacing": settings.get("grid_spacing", 0.35),
        "padding": settings.get("padding", 3.0),
        "max_axis_points": settings.get("max_axis_points", 72),
        "interpolation_factor": 1,
        "interpolation_enabled": False,
        "interpolation_method": "linear",
        "interpolation_grid_spacing": None,
        "interpolation_max_axis_points": None,
    }
    return normalize_mo_grid_options(values)


def _grid_signature(options: Mapping[str, Any]) -> str:
    normalized = normalize_mo_grid_options(options)
    return ";".join(f"{name}={normalized[name]!r}" for name in sorted(normalized))


def build_mo_grid_cache_key(
    mol: Molecule,
    orbital: Mapping[str, Any],
    grid_options: Mapping[str, Any] | None = None,
) -> MoGridCacheKey:
    try:
        orbital_index = int(orbital.get("index"))
    except Exception:
        orbital_index = int(orbital.get("rank_index") or -1)
    spin = str(orbital.get("spin") or orbital.get("spin_label") or "")
    return MoGridCacheKey(
        document_id=id(mol),
        source_identity=_source_identity(mol),
        geometry_signature=_geometry_signature(mol),
        orbital_index=orbital_index,
        spin=spin,
        coefficient_signature=_coefficient_signature(orbital),
        basis_revision=_basis_revision(mol),
        grid_signature=_grid_signature(grid_options or {}),
    )


class MoGridCache:
    """Small process-local LRU for generated MO scalar volumes."""

    def __init__(self, max_entries: int = 12) -> None:
        self.max_entries = max(1, int(max_entries))
        self._entries: OrderedDict[MoGridCacheKey, CubeData] = OrderedDict()

    def get(self, key: MoGridCacheKey) -> CubeData | None:
        cube = self._entries.get(key)
        if cube is not None:
            self._entries.move_to_end(key)
        return cube

    def put(self, key: MoGridCacheKey, cube: CubeData) -> CubeData:
        self._entries[key] = cube
        self._entries.move_to_end(key)
        while len(self._entries) > self.max_entries:
            self._entries.popitem(last=False)
        return cube

    def remove(self, key: MoGridCacheKey) -> bool:
        return self._entries.pop(key, None) is not None

    def clear(self) -> None:
        self._entries.clear()

    def clear_document(self, mol: Molecule) -> int:
        document_id = id(mol)
        keys = [key for key in self._entries if key.document_id == document_id]
        for key in keys:
            self._entries.pop(key, None)
        return len(keys)

    def keys(self) -> tuple[MoGridCacheKey, ...]:
        return tuple(self._entries.keys())

    def __len__(self) -> int:
        return len(self._entries)
