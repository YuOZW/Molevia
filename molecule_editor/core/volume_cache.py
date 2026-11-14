from __future__ import annotations

"""Small in-memory manager for generated orbital/density/ESP volume grids.

The cache is intentionally process-local and backend-neutral.  It stores
``CubeData`` objects and lightweight metadata so molecular-orbital dialogs,
Cube arithmetic, and surface-map tools can reuse generated fields without
recomputing them.  Persistence is deliberately not part of this class: large
volumes should be saved explicitly as cube files.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Optional, Sequence

from molecule_editor.core.models import CubeData, Molecule
from molecule_editor.core.volume_analysis import cube_to_volume_grid, estimate_volume_memory


@dataclass(frozen=True)
class VolumeCacheKey:
    source_id: str
    kind: str
    label: str = ""
    mo_index: Optional[int] = None
    spin: str = ""
    grid_signature: str = ""

    def as_text(self) -> str:
        parts = [self.source_id, self.kind, self.label]
        if self.spin:
            parts.append(self.spin)
        if self.mo_index is not None:
            parts.append(f"MO{self.mo_index}")
        if self.grid_signature:
            parts.append(self.grid_signature)
        return " | ".join(str(p) for p in parts if str(p))


@dataclass
class VolumeCacheEntry:
    key: VolumeCacheKey
    cube: CubeData
    created_utc: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    source_path: str = ""
    note: str = ""
    tags: tuple[str, ...] = ()

    @property
    def scalar_range(self) -> tuple[float, float]:
        return tuple(float(v) for v in self.cube.scalar_range)  # type: ignore[return-value]

    @property
    def dimensions(self) -> tuple[int, int, int]:
        grid = cube_to_volume_grid(self.cube)
        return grid.dimensions

    @property
    def memory_message(self) -> str:
        grid = cube_to_volume_grid(self.cube)
        return estimate_volume_memory(grid.dimensions).message

    def summary(self) -> str:
        lo, hi = self.scalar_range
        return f"{self.key.as_text()} dims={self.dimensions} range={lo:.4g}..{hi:.4g}"


class VolumeCache:
    def __init__(self) -> None:
        self._entries: dict[VolumeCacheKey, VolumeCacheEntry] = {}

    def put(self, entry: VolumeCacheEntry, *, replace: bool = True) -> VolumeCacheEntry:
        if not replace and entry.key in self._entries:
            raise KeyError(f"volume cache entry already exists: {entry.key.as_text()}")
        self._entries[entry.key] = entry
        return entry

    def put_cube(
        self,
        cube: CubeData,
        *,
        source_id: str,
        kind: Optional[str] = None,
        label: Optional[str] = None,
        mo_index: Optional[int] = None,
        spin: str = "",
        grid_signature: str = "",
        note: str = "",
        tags: Sequence[str] = (),
        replace: bool = True,
    ) -> VolumeCacheEntry:
        key = VolumeCacheKey(
            source_id=str(source_id or "volume"),
            kind=str(kind or cube.kind or "scalar"),
            label=str(label if label is not None else cube.label or ""),
            mo_index=mo_index,
            spin=str(spin or ""),
            grid_signature=str(grid_signature or grid_signature_for_cube(cube)),
        )
        return self.put(VolumeCacheEntry(key=key, cube=cube, source_path=str(cube.path or ""), note=note, tags=tuple(tags)), replace=replace)

    def get(self, key: VolumeCacheKey) -> Optional[VolumeCacheEntry]:
        return self._entries.get(key)

    def remove(self, key: VolumeCacheKey) -> bool:
        return self._entries.pop(key, None) is not None

    def clear(self) -> None:
        self._entries.clear()

    def entries(self, *, kind: Optional[str] = None, source_id: Optional[str] = None) -> list[VolumeCacheEntry]:
        out = list(self._entries.values())
        if kind is not None:
            out = [e for e in out if e.key.kind == kind]
        if source_id is not None:
            out = [e for e in out if e.key.source_id == source_id]
        return sorted(out, key=lambda e: (e.key.source_id, e.key.kind, e.key.spin, e.key.mo_index or -10**9, e.key.label))

    def __len__(self) -> int:
        return len(self._entries)

    def __iter__(self) -> Iterable[VolumeCacheEntry]:
        return iter(self.entries())


def grid_signature_for_cube(cube: CubeData) -> str:
    grid = cube_to_volume_grid(cube)
    axes = ";".join(",".join(f"{float(v):.6g}" for v in axis) for axis in grid.axes)
    origin = ",".join(f"{float(v):.6g}" for v in grid.origin)
    return f"dims={grid.dimensions};origin={origin};axes={axes};units={grid.units}"


def molecule_volume_source_id(mol: Molecule) -> str:
    if mol.path:
        return str(mol.path)
    return str(mol.name or f"molecule-{id(mol)}")


@dataclass(frozen=True)
class OrbitalShortcut:
    label: str
    index: int
    spin: str = ""
    rank: str = ""
    energy_ev: Optional[float] = None
    record: dict[str, Any] = field(default_factory=dict)


def orbital_shortcuts_from_analysis(analysis: dict[str, Any] | None, *, window: int = 2) -> list[OrbitalShortcut]:
    """Return HOMO/LUMO quick-select records from an orbital_analysis dict."""

    orbitals = list((analysis or {}).get("orbitals") or [])
    out: list[OrbitalShortcut] = []
    for rec in orbitals:
        rank = str(rec.get("rank") or "")
        base = rank.replace("α-", "").replace("β-", "")
        keep = base in {"HOMO", "LUMO"}
        if not keep:
            for prefix in ("HOMO-", "LUMO+"):
                if base.startswith(prefix):
                    try:
                        keep = int(base.split(prefix, 1)[1]) <= int(window)
                    except Exception:
                        keep = False
                    break
        if not keep:
            continue
        try:
            index = int(rec.get("index"))
        except Exception:
            continue
        energy = rec.get("energy_ev")
        out.append(OrbitalShortcut(
            label=f"{rec.get('spin_label') or rec.get('spin') or ''} {base}".strip(),
            index=index,
            spin=str(rec.get("spin") or ""),
            rank=rank,
            energy_ev=float(energy) if isinstance(energy, (int, float)) else None,
            record=dict(rec),
        ))
    return out
