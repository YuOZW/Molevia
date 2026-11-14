from __future__ import annotations

"""Backend-neutral manager for Cube/FCHK/ESP surfaces.

The manager deliberately stores only lightweight state plus ``CubeData`` and
``VolumeCache`` entries.  VTK actors, mappers, Qt widgets, and renderer state are
created outside this module so tests and file workflows remain usable in
headless environments.
"""

from dataclasses import asdict, dataclass, field, replace
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

from molecule_editor.core.models import CubeData, Molecule
from molecule_editor.core.volume_cache import VolumeCache, VolumeCacheEntry, molecule_volume_source_id
from molecule_editor.core.mo_grid_cache import MoGridCache, build_mo_grid_cache_key, normalize_mo_grid_options

Color = tuple[float, float, float, float]


def _rgba(value: Sequence[float], default: Color) -> Color:
    try:
        parts = tuple(float(v) for v in list(value)[:4])
        if len(parts) == 3:
            return (parts[0], parts[1], parts[2], 1.0)
        if len(parts) == 4:
            return parts  # type: ignore[return-value]
    except Exception:
        pass
    return default


@dataclass(frozen=True)
class SurfaceDisplaySettings:
    """User-visible rendering state for one managed surface."""

    isovalue: float = 0.02
    opacity: float = 0.65
    visible: bool = True
    show_positive_lobe: bool = True
    show_negative_lobe: bool = True
    positive_color: Color = (0.90, 0.20, 0.20, 1.0)
    negative_color: Color = (0.20, 0.30, 0.90, 1.0)
    color_map: str = "phase"
    mapped_color_surface_id: str = ""
    wireframe: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "isovalue", abs(float(self.isovalue)))
        object.__setattr__(self, "opacity", max(0.0, min(1.0, float(self.opacity))))
        object.__setattr__(self, "positive_color", _rgba(self.positive_color, (0.90, 0.20, 0.20, 1.0)))
        object.__setattr__(self, "negative_color", _rgba(self.negative_color, (0.20, 0.30, 0.90, 1.0)))

    @classmethod
    def for_cube(cls, cube: CubeData, *, isovalue: Optional[float] = None) -> "SurfaceDisplaySettings":
        kind = str(cube.kind or "scalar")
        lo, hi = (float(cube.scalar_range[0]), float(cube.scalar_range[1]))
        max_abs = max(abs(lo), abs(hi), 1.0e-12)
        default_iso = float(isovalue) if isovalue is not None else max_abs * 0.20
        if kind in {"electron_density", "density", "esp"}:
            # Density and ESP scalar fields are normally displayed as a single
            # positive isosurface unless the user explicitly enables the other
            # side.  MO and spin-density fields default to positive/negative.
            return cls(isovalue=default_iso, show_positive_lobe=True, show_negative_lobe=False, color_map="solid")
        return cls(isovalue=default_iso, show_positive_lobe=True, show_negative_lobe=True, color_map="phase")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["positive_color"] = list(self.positive_color)
        data["negative_color"] = list(self.negative_color)
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "SurfaceDisplaySettings":
        data = dict(data or {})
        return cls(
            isovalue=float(data.get("isovalue", 0.02)),
            opacity=float(data.get("opacity", 0.65)),
            visible=bool(data.get("visible", True)),
            show_positive_lobe=bool(data.get("show_positive_lobe", True)),
            show_negative_lobe=bool(data.get("show_negative_lobe", True)),
            positive_color=_rgba(data.get("positive_color", (0.90, 0.20, 0.20, 1.0)), (0.90, 0.20, 0.20, 1.0)),
            negative_color=_rgba(data.get("negative_color", (0.20, 0.30, 0.90, 1.0)), (0.20, 0.30, 0.90, 1.0)),
            color_map=str(data.get("color_map", "phase")),
            mapped_color_surface_id=str(data.get("mapped_color_surface_id", "")),
            wireframe=bool(data.get("wireframe", False)),
        )


@dataclass(frozen=True)
class ManagedSurface:
    surface_id: str
    label: str
    source_type: str
    cube: CubeData
    settings: SurfaceDisplaySettings
    cache_key_text: str = ""
    source_id: str = ""
    note: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_state_dict(self) -> dict[str, Any]:
        return {
            "surface_id": self.surface_id,
            "label": self.label,
            "source_type": self.source_type,
            "cube_label": self.cube.label or self.label,
            "cube_kind": self.cube.kind,
            "cube_path": self.cube.path,
            "cache_key_text": self.cache_key_text,
            "source_id": self.source_id,
            "note": self.note,
            "settings": self.settings.to_dict(),
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class SurfaceRenderPlan:
    surface_id: str
    label: str
    lobe: str
    isovalue: float
    opacity: float
    color: Color
    color_map: str
    mapped_color_surface_id: str = ""
    wireframe: bool = False


@dataclass(frozen=True)
class SurfaceImageExportOptions:
    width: int = 2400
    height: int = 1800
    transparent_background: bool = False
    include_molecule: bool = True
    include_labels: bool = True
    dpi: int = 300


@dataclass(frozen=True)
class SurfaceImageExportPlan:
    visible_surface_ids: tuple[str, ...]
    width: int
    height: int
    transparent_background: bool
    include_molecule: bool
    include_labels: bool
    dpi: int


class SurfaceManager:
    """Manage multiple orbital/density/ESP surfaces and their display state."""

    def __init__(self, cache: Optional[VolumeCache] = None, mo_grid_cache: Optional[MoGridCache] = None) -> None:
        self.cache = cache if cache is not None else VolumeCache()
        self.mo_grid_cache = mo_grid_cache if mo_grid_cache is not None else MoGridCache(max_entries=12)
        self._surfaces: dict[str, ManagedSurface] = {}
        self._counter = 0

    def _next_id(self) -> str:
        self._counter += 1
        return f"surface-{self._counter:03d}"

    def _put_surface(
        self,
        cube: CubeData,
        *,
        source_type: str,
        source_id: str,
        label: Optional[str] = None,
        settings: Optional[SurfaceDisplaySettings] = None,
        note: str = "",
        metadata: Optional[Mapping[str, Any]] = None,
        surface_id: Optional[str] = None,
    ) -> ManagedSurface:
        label_text = str(label or cube.label or Path(cube.path or source_type).stem or source_type)
        entry = self.cache.put_cube(
            cube,
            source_id=str(source_id or "surface"),
            kind=cube.kind or source_type,
            label=label_text,
            note=note,
            tags=("surface_manager", source_type),
        )
        sid = surface_id or self._next_id()
        if sid.startswith("surface-"):
            try:
                self._counter = max(self._counter, int(sid.rsplit("-", 1)[1]))
            except Exception:
                pass
        record = ManagedSurface(
            surface_id=sid,
            label=label_text,
            source_type=str(source_type),
            cube=cube,
            settings=settings or SurfaceDisplaySettings.for_cube(cube),
            cache_key_text=entry.key.as_text(),
            source_id=str(source_id or "surface"),
            note=note,
            metadata=dict(metadata or {}),
        )
        self._surfaces[sid] = record
        return record

    def register_cube_surface(
        self,
        cube: CubeData,
        *,
        source_id: str = "cube",
        label: Optional[str] = None,
        settings: Optional[SurfaceDisplaySettings] = None,
        note: str = "registered cube surface",
    ) -> ManagedSurface:
        return self._put_surface(cube, source_type=cube.kind or "cube", source_id=source_id, label=label, settings=settings, note=note)

    def register_esp_surface(
        self,
        cube: CubeData,
        *,
        source_id: str = "esp",
        label: Optional[str] = None,
        settings: Optional[SurfaceDisplaySettings] = None,
    ) -> ManagedSurface:
        return self._put_surface(cube, source_type="esp", source_id=source_id, label=label, settings=settings, note="registered ESP surface")

    def register_fchk_orbital_surface(self, mol: Molecule, orbital: Mapping[str, Any], **grid_options: Any) -> ManagedSurface:
        from molecule_editor.core.fchk import make_fchk_orbital_preview_cube

        normalized_options = normalize_mo_grid_options(grid_options)
        cache_key = build_mo_grid_cache_key(mol, orbital, normalized_options)
        cube = self.mo_grid_cache.get(cache_key)
        if cube is None:
            cube = make_fchk_orbital_preview_cube(mol, dict(orbital), **normalized_options)
            self.mo_grid_cache.put(cache_key, cube)
        label = str(orbital.get("rank") or cube.label or f"MO {orbital.get('index', '?')}")
        return self._put_surface(
            cube,
            source_type="fchk_orbital",
            source_id=molecule_volume_source_id(mol),
            label=label,
            note="generated from FCHK orbital",
            metadata={"orbital": dict(orbital)},
        )

    def register_density_surface(self, mol: Molecule, density_kind: str = "electron_density", **grid_options: Any) -> ManagedSurface:
        from molecule_editor.core.fchk import make_molecule_density_preview_cube

        kind = str(density_kind or "electron_density")
        cube = make_molecule_density_preview_cube(mol, kind, **grid_options)
        settings = SurfaceDisplaySettings.for_cube(cube)
        if kind == "spin_density":
            settings = replace(settings, show_negative_lobe=True, color_map="phase")
        return self._put_surface(
            cube,
            source_type=kind,
            source_id=molecule_volume_source_id(mol),
            label=cube.label or kind,
            settings=settings,
            note=f"generated {kind} surface",
        )

    def get(self, surface_id: str) -> ManagedSurface:
        try:
            return self._surfaces[str(surface_id)]
        except KeyError as exc:
            raise KeyError(f"unknown surface id: {surface_id}") from exc

    def surfaces(self) -> list[ManagedSurface]:
        return list(self._surfaces.values())

    def visible_surfaces(self) -> list[ManagedSurface]:
        return [surface for surface in self.surfaces() if surface.settings.visible]

    def visible_surface_ids(self) -> list[str]:
        return [surface.surface_id for surface in self.visible_surfaces()]

    def remove(self, surface_id: str) -> bool:
        return self._surfaces.pop(str(surface_id), None) is not None

    def clear(self) -> None:
        self._surfaces.clear()

    def update_settings(self, surface_id: str, settings: SurfaceDisplaySettings) -> ManagedSurface:
        record = self.get(surface_id)
        updated = replace(record, settings=settings)
        self._surfaces[record.surface_id] = updated
        return updated

    def patch_settings(self, surface_id: str, **changes: Any) -> ManagedSurface:
        record = self.get(surface_id)
        return self.update_settings(record.surface_id, replace(record.settings, **changes))

    def set_visibility(self, surface_id: str, visible: bool) -> ManagedSurface:
        return self.patch_settings(surface_id, visible=bool(visible))

    def set_isovalue(self, surface_id: str, isovalue: float) -> ManagedSurface:
        return self.patch_settings(surface_id, isovalue=abs(float(isovalue)))

    def set_opacity(self, surface_id: str, opacity: float) -> ManagedSurface:
        return self.patch_settings(surface_id, opacity=max(0.0, min(1.0, float(opacity))))

    def set_lobes(self, surface_id: str, *, positive: Optional[bool] = None, negative: Optional[bool] = None) -> ManagedSurface:
        record = self.get(surface_id)
        return self.patch_settings(
            surface_id,
            show_positive_lobe=record.settings.show_positive_lobe if positive is None else bool(positive),
            show_negative_lobe=record.settings.show_negative_lobe if negative is None else bool(negative),
        )

    def set_color_map(self, surface_id: str, *, color_map: str, mapped_color_surface_id: str = "") -> ManagedSurface:
        if mapped_color_surface_id:
            self.get(mapped_color_surface_id)
        return self.patch_settings(surface_id, color_map=str(color_map), mapped_color_surface_id=str(mapped_color_surface_id))

    def render_plans(self, surface_id: Optional[str] = None) -> list[SurfaceRenderPlan]:
        records: Iterable[ManagedSurface]
        if surface_id is None:
            records = self.visible_surfaces()
        else:
            records = [self.get(surface_id)]
        plans: list[SurfaceRenderPlan] = []
        for record in records:
            settings = record.settings
            if not settings.visible:
                continue
            if settings.show_positive_lobe:
                plans.append(SurfaceRenderPlan(
                    record.surface_id,
                    record.label,
                    "positive",
                    abs(settings.isovalue),
                    settings.opacity,
                    settings.positive_color,
                    settings.color_map,
                    settings.mapped_color_surface_id,
                    settings.wireframe,
                ))
            if settings.show_negative_lobe:
                plans.append(SurfaceRenderPlan(
                    record.surface_id,
                    record.label,
                    "negative",
                    -abs(settings.isovalue),
                    settings.opacity,
                    settings.negative_color,
                    settings.color_map,
                    settings.mapped_color_surface_id,
                    settings.wireframe,
                ))
        return plans

    def image_export_plan(self, options: Optional[SurfaceImageExportOptions] = None) -> SurfaceImageExportPlan:
        opts = options or SurfaceImageExportOptions()
        return SurfaceImageExportPlan(
            visible_surface_ids=tuple(self.visible_surface_ids()),
            width=int(opts.width),
            height=int(opts.height),
            transparent_background=bool(opts.transparent_background),
            include_molecule=bool(opts.include_molecule),
            include_labels=bool(opts.include_labels),
            dpi=int(opts.dpi),
        )

    def to_state_dict(self) -> dict[str, Any]:
        return {"schema_version": 1, "surfaces": [surface.to_state_dict() for surface in self.surfaces()]}

    @classmethod
    def from_state_dict(cls, state: Mapping[str, Any], *, cube_lookup: Optional[Mapping[str, CubeData]] = None, cache: Optional[VolumeCache] = None) -> "SurfaceManager":
        manager = cls(cache=cache)
        lookup = dict(cube_lookup or {})
        for item in list(state.get("surfaces") or []):
            if not isinstance(item, Mapping):
                continue
            label = str(item.get("label") or item.get("cube_label") or item.get("surface_id") or "surface")
            cube = lookup.get(str(item.get("cube_label") or "")) or lookup.get(label) or lookup.get(str(item.get("surface_id") or ""))
            if cube is None:
                # State files intentionally do not embed large grids.  Skip
                # surfaces whose volume data is unavailable rather than creating
                # a misleading placeholder.
                continue
            manager._put_surface(
                cube,
                source_type=str(item.get("source_type") or cube.kind or "cube"),
                source_id=str(item.get("source_id") or "surface"),
                label=label,
                settings=SurfaceDisplaySettings.from_dict(item.get("settings") if isinstance(item.get("settings"), Mapping) else None),
                note=str(item.get("note") or "restored surface"),
                metadata=item.get("metadata") if isinstance(item.get("metadata"), Mapping) else None,
                surface_id=str(item.get("surface_id") or ""),
            )
        return manager

    def save_state(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_state_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load_state(cls, path: str | Path, *, cube_lookup: Optional[Mapping[str, CubeData]] = None, cache: Optional[VolumeCache] = None) -> "SurfaceManager":
        return cls.from_state_dict(json.loads(Path(path).read_text(encoding="utf-8")), cube_lookup=cube_lookup, cache=cache)
