from __future__ import annotations

"""Backend-neutral workflow for Cube/ESP/surface-map analysis.

The workflow owns validation and provenance while leaving Qt and VTK at the
boundary.  VolumeCache is the source of selectable scalar fields; rendering
requests contain only backend-neutral grids and display settings.
"""

from dataclasses import dataclass, replace
from typing import Optional, Sequence

from molecule_editor.core.esp_grid import EspGridOptions, available_esp_charge_sources, evaluate_point_charge_esp_grid
from molecule_editor.core.models import CubeData, Molecule
from molecule_editor.core.orbital_display_defaults import (
    DEFAULT_ISOVALUE_BY_DATA_KIND,
    DEFAULT_MOLECULAR_ORBITAL_ISOVALUE,
    QUALITY_PRESETS,
    RECOMMENDED_ELECTRON_DENSITY_ISOVALUE,
)
from molecule_editor.core.orbital_grid import GridSpec
from molecule_editor.core.volume_analysis import cube_to_volume_grid
from molecule_editor.core.volume_cache import VolumeCache, VolumeCacheEntry, molecule_volume_source_id
from molecule_editor.rendering.surface_colormap import SurfaceColorMapPlan, SurfaceColorMapSettings, SurfaceColorRange


_DENSITY_KINDS = {"density", "electron_density"}


@dataclass(frozen=True)
class SurfaceDisplayRequest:
    entry: VolumeCacheEntry
    cube: CubeData
    isovalue: float
    opacity: float
    show_positive: bool = True
    show_negative: bool = True
    commit: bool = False

    def committed(self) -> "SurfaceDisplayRequest":
        return replace(self, commit=True)


@dataclass(frozen=True)
class MappedSurfaceDisplayRequest:
    surface_entry: VolumeCacheEntry
    color_entry: VolumeCacheEntry
    plan: SurfaceColorMapPlan
    isovalue: float
    opacity: float
    show_positive: bool = True
    show_negative: bool = False
    resampled: bool = False
    commit: bool = False

    @property
    def color_range(self) -> SurfaceColorRange:
        return self.plan.settings.range

    def committed(self) -> "MappedSurfaceDisplayRequest":
        return replace(self, commit=True)


@dataclass(frozen=True)
class EspGenerationRequest:
    quality: str = "Medium"
    charge_source: str = "auto"


@dataclass(frozen=True)
class PreparedEspVolume:
    cube: CubeData
    source_id: str
    quality: str
    charge_source: str
    note: str


class SurfaceMapWorkflow:
    def __init__(self, cache: Optional[VolumeCache] = None) -> None:
        self.cache = cache if cache is not None else VolumeCache()

    def entries(self) -> list[VolumeCacheEntry]:
        return self.cache.entries()

    def surface_entries(self) -> list[VolumeCacheEntry]:
        return [entry for entry in self.cache.entries() if entry.cube.grid is not None or entry.cube.image is not None]

    def preferred_esp_entries(self) -> list[VolumeCacheEntry]:
        """Return ESP fields with program-generated/quantitative data first."""

        entries = [
            entry
            for entry in self.cache.entries()
            if entry.key.kind == "esp"
            or any(token in f"{entry.key.label} {entry.source_path}".lower() for token in ("esp", "potential", "mep"))
        ]

        def rank(entry: VolumeCacheEntry) -> tuple[int, str]:
            tags = {str(tag).lower() for tag in entry.tags}
            options = dict(getattr(entry.cube, "render_options", {}) or {})
            point_charge = "point_charge_esp" in tags or options.get("esp_source") == "point_charge_estimate"
            quantitative = "quantitative" in tags or bool(options.get("quantitative"))
            if quantitative and not point_charge:
                bucket = 0
            elif not point_charge:
                bucket = 1
            else:
                bucket = 2
            return bucket, entry.key.as_text()

        return sorted(entries, key=rank)

    @staticmethod
    def default_isovalue(cube: CubeData) -> float:
        kind = str(cube.kind or "scalar").lower()
        if kind in _DENSITY_KINDS:
            return RECOMMENDED_ELECTRON_DENSITY_ISOVALUE
        if kind in DEFAULT_ISOVALUE_BY_DATA_KIND:
            return float(DEFAULT_ISOVALUE_BY_DATA_KIND[kind])
        lo, hi = cube.scalar_range
        max_abs = max(abs(float(lo)), abs(float(hi)), 1.0e-12)
        return max_abs * 0.20 if max_abs > 1.0e-10 else DEFAULT_MOLECULAR_ORBITAL_ISOVALUE

    def prepare_surface_request(
        self,
        entry: VolumeCacheEntry,
        *,
        isovalue: Optional[float],
        opacity: float,
        show_positive: bool,
        show_negative: bool,
        commit: bool = False,
    ) -> SurfaceDisplayRequest:
        if not show_positive and not show_negative:
            raise ValueError("正または負の表面を少なくとも1つ選択してください。")
        iso = self.default_isovalue(entry.cube) if isovalue is None else abs(float(isovalue))
        if iso <= 0.0:
            raise ValueError("等値面値は0より大きい値にしてください。")
        return SurfaceDisplayRequest(
            entry=entry,
            cube=entry.cube,
            isovalue=iso,
            opacity=max(0.0, min(1.0, float(opacity))),
            show_positive=bool(show_positive),
            show_negative=bool(show_negative),
            commit=bool(commit),
        )

    def prepare_mapped_surface_request(
        self,
        surface_entry: VolumeCacheEntry,
        color_entry: VolumeCacheEntry,
        *,
        isovalue: Optional[float],
        opacity: float,
        show_positive: bool = True,
        show_negative: bool = False,
        resample: bool = False,
        auto_range: bool = True,
        manual_min: Optional[float] = None,
        manual_max: Optional[float] = None,
        percentile: float = 99.0,
        commit: bool = False,
    ) -> MappedSurfaceDisplayRequest:
        if not show_positive and not show_negative:
            raise ValueError("正または負の表面を少なくとも1つ選択してください。")
        surface_grid = cube_to_volume_grid(surface_entry.cube)
        color_grid = cube_to_volume_grid(color_entry.cube)
        if auto_range:
            plan = SurfaceColorMapPlan.build(surface_grid, color_grid, settings=None, resample=bool(resample))
        else:
            if manual_min is None or manual_max is None:
                raise ValueError("手動カラーレンジには最小値と最大値が必要です。")
            if float(manual_min) >= 0.0 or float(manual_max) <= 0.0:
                raise ValueError("ESPの手動カラーレンジは0をまたぐ範囲にしてください。")
            color_range = SurfaceColorRange(float(manual_min), float(manual_max))
            settings = SurfaceColorMapSettings(color_range, opacity=1.0)
            plan = SurfaceColorMapPlan.build(surface_grid, color_grid, settings=settings, resample=bool(resample))
        iso = self.default_isovalue(surface_entry.cube) if isovalue is None else abs(float(isovalue))
        if iso <= 0.0:
            raise ValueError("等値面値は0より大きい値にしてください。")
        return MappedSurfaceDisplayRequest(
            surface_entry=surface_entry,
            color_entry=color_entry,
            plan=plan,
            isovalue=iso,
            opacity=max(0.0, min(1.0, float(opacity))),
            show_positive=bool(show_positive),
            show_negative=bool(show_negative),
            resampled=plan.resampled,
            commit=bool(commit),
        )

    @staticmethod
    def available_charge_sources(mol: Molecule) -> Sequence[str]:
        return available_esp_charge_sources(mol)

    def prepare_esp_volume(
        self,
        mol: Molecule,
        *,
        quality: str = "Medium",
        charge_source: str = "auto",
    ) -> PreparedEspVolume:
        quality_key = str(quality or "Medium")
        preset = QUALITY_PRESETS.get(quality_key)
        if preset is None:
            raise ValueError(f"未対応の品質です: {quality_key}")
        spec = GridSpec(
            spacing=float(preset["grid_spacing"]),
            padding=float(preset["padding"]),
            max_axis_points=int(preset["max_axis_points"]),
            normalize=False,
        )
        result = evaluate_point_charge_esp_grid(mol, spec=spec, options=EspGridOptions(charge_source=charge_source))
        label = f"ESP推定 ({result.charge_source}, {quality_key})"
        cube = CubeData(
            path="",
            image=None,
            scalar_range=result.scalar_range,
            kind="esp",
            label=label,
            grid=result.grid,
            render_options={
                "esp_source": "point_charge_estimate",
                "charge_source": result.charge_source,
                "quality": quality_key,
                "quantitative": False,
                "scalar_units": "relative_coulomb",
            },
        )
        note = f"{result.note}; 定量ESPには外部プログラム生成Cubeを優先してください。"
        return PreparedEspVolume(
            cube=cube,
            source_id=molecule_volume_source_id(mol),
            quality=quality_key,
            charge_source=result.charge_source,
            note=note,
        )

    def register_esp_volume(self, prepared: PreparedEspVolume) -> VolumeCacheEntry:
        return self.cache.put_cube(
            prepared.cube,
            source_id=prepared.source_id,
            kind="esp",
            label=prepared.cube.label,
            note=prepared.note,
            tags=("surface_map", "esp", "point_charge_esp", f"quality:{prepared.quality}", f"charges:{prepared.charge_source}"),
        )
