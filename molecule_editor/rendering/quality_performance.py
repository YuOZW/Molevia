from __future__ import annotations

"""Rendering quality and performance planning helpers for Molevia 1.1.95.

The functions in this module are deliberately backend-neutral.  They prepare
small serializable plans for anti-aliasing, transparency, selection highlights,
label readability, surface rendering, cache memory diagnostics, and export
quality.  VTK actors/mappers and Qt widgets are intentionally not stored here.
"""

from dataclasses import asdict, dataclass
from typing import Iterable, Sequence

from molecule_editor.config.constants import EXPORT_IMAGE_SCALE_MAX
from molecule_editor.core.models import Molecule
from molecule_editor.rendering.lod import lod_level_for_counts
from molecule_editor.rendering.quality import RenderingQualityPreset, get_rendering_quality_preset
from molecule_editor.settings.display_geometry_cache import DisplayGeometryCache, estimate_molecule_geometry_bytes


@dataclass(frozen=True)
class SelectionHighlightPlan:
    selected_count: int
    atom_count: int
    radius_factor: float
    opacity: float
    glyph_resolution: int
    outline_width_px: int
    temporary_hide_during_interaction: bool

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class LabelReadabilityPlan:
    label_count: int
    text_color: str
    outline_color: str
    outline_width_px: int
    shadow: bool
    enable_depth_offset: bool
    max_static_labels: int
    max_interactive_labels: int

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class SurfaceRenderingOptimizationPlan:
    surface_count: int
    total_grid_points: int
    transparent: bool
    depth_peeling_required: bool
    decimation_target_reduction: float
    normal_smoothing: bool
    scalar_lod_stride: int
    interactive_wireframe_preview: bool
    memory_pressure: str

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ImageExportQualityPlan:
    width: int
    height: int
    scale: int
    transparent_background: bool
    antialiasing_preset: str
    estimated_pixels: int
    high_resolution: bool
    warnings: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["warnings"] = list(self.warnings)
        return data


@dataclass(frozen=True)
class MemoryDiagnostics:
    atom_count: int = 0
    bond_count: int = 0
    selection_count: int = 0
    label_count: int = 0
    estimated_bytes: int = 0
    memory_pressure: str = "normal"
    recommendations: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["recommendations"] = list(self.recommendations)
        return data

    def to_text(self) -> str:
        recs = ", ".join(self.recommendations) if self.recommendations else "none"
        return (
            "Molecule rendering memory diagnostics\n"
            f"atoms: {self.atom_count}\n"
            f"bonds: {self.bond_count}\n"
            f"selection_count: {self.selection_count}\n"
            f"label_count: {self.label_count}\n"
            f"estimated_bytes: {self.estimated_bytes}\n"
            f"memory_pressure: {self.memory_pressure}\n"
            f"recommendations: {recs}"
        )


@dataclass(frozen=True)
class CacheMemoryDiagnostics:
    entry_count: int
    estimated_bytes: int
    max_estimated_bytes: int | None
    hit_rate: float
    hits: int
    misses: int
    evictions: int
    memory_pressure: str
    entry_summaries: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["entry_summaries"] = list(self.entry_summaries)
        return data

    def to_text(self) -> str:
        limit = "unlimited" if self.max_estimated_bytes is None else str(self.max_estimated_bytes)
        lines = [
            "DisplayGeometry cache memory diagnostics",
            f"entries: {self.entry_count}",
            f"estimated_bytes: {self.estimated_bytes}",
            f"max_estimated_bytes: {limit}",
            f"hit_rate: {self.hit_rate:.1%}",
            f"hits: {self.hits}",
            f"misses: {self.misses}",
            f"evictions: {self.evictions}",
            f"memory_pressure: {self.memory_pressure}",
            "entries_detail:",
        ]
        lines.extend(f"  - {line}" for line in self.entry_summaries or ("none",))
        return "\n".join(lines)


@dataclass(frozen=True)
class RenderingQualityPerformancePlan:
    lod_level: str
    anti_aliasing: RenderingQualityPreset
    transparent_rendering: RenderingQualityPreset
    selection_highlight: SelectionHighlightPlan
    label_readability: LabelReadabilityPlan
    surface_rendering: SurfaceRenderingOptimizationPlan
    image_export: ImageExportQualityPlan
    memory: MemoryDiagnostics

    def as_dict(self) -> dict[str, object]:
        return {
            "lod_level": self.lod_level,
            "anti_aliasing": self.anti_aliasing.to_dict(),
            "transparent_rendering": self.transparent_rendering.to_dict(),
            "selection_highlight": self.selection_highlight.as_dict(),
            "label_readability": self.label_readability.as_dict(),
            "surface_rendering": self.surface_rendering.as_dict(),
            "image_export": self.image_export.as_dict(),
            "memory": self.memory.as_dict(),
        }

    def summary(self) -> str:
        transparent = "transparent" if self.transparent_rendering.depth_peeling else "opaque"
        return (
            f"Rendering quality plan: lod={self.lod_level}, aa={self.anti_aliasing.preset_id}, "
            f"{transparent}, labels={self.label_readability.label_count}, export_scale={self.image_export.scale}, "
            f"memory={self.memory.memory_pressure}"
        )


def build_selection_highlight_plan(*, selected_count: int, atom_count: int) -> SelectionHighlightPlan:
    selected = max(0, int(selected_count))
    atoms = max(0, int(atom_count))
    if atoms >= 12_000 or selected >= 2_000:
        resolution = 12
        opacity = 0.24
        hide = True
    elif atoms >= 3_000 or selected >= 500:
        resolution = 18
        opacity = 0.30
        hide = True
    else:
        resolution = 24
        opacity = 0.36
        hide = False
    radius_factor = 1.13 if selected <= 1 else 1.18 if selected < 100 else 1.24
    outline_width = 2 if atoms < 3000 else 3
    return SelectionHighlightPlan(
        selected_count=selected,
        atom_count=atoms,
        radius_factor=radius_factor,
        opacity=opacity,
        glyph_resolution=resolution,
        outline_width_px=outline_width,
        temporary_hide_during_interaction=hide,
    )


def _relative_luminance(rgb: Sequence[float]) -> float:
    vals = []
    for raw in list(rgb)[:3]:
        c = max(0.0, min(1.0, float(raw)))
        vals.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    while len(vals) < 3:
        vals.append(1.0)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def build_label_readability_plan(*, background_rgb: Sequence[float] = (1.0, 1.0, 1.0), label_count: int = 0) -> LabelReadabilityPlan:
    count = max(0, int(label_count))
    dark_background = _relative_luminance(background_rgb) < 0.45
    text_color = "white" if dark_background else "black"
    outline_color = "black" if dark_background else "white"
    outline_width = 2 if count < 500 else 3
    max_static = 2000 if count <= 2000 else 2000
    max_interactive = 250 if count > 500 else 500
    return LabelReadabilityPlan(
        label_count=count,
        text_color=text_color,
        outline_color=outline_color,
        outline_width_px=outline_width,
        shadow=count < 1500,
        enable_depth_offset=True,
        max_static_labels=max_static,
        max_interactive_labels=max_interactive,
    )


def _pressure_from_ratio(ratio: float) -> str:
    if ratio >= 1.0:
        return "critical"
    if ratio >= 0.80:
        return "high"
    if ratio >= 0.55:
        return "watch"
    return "normal"


def build_surface_rendering_optimization_plan(
    *, surface_count: int, total_grid_points: int, transparent: bool = False
) -> SurfaceRenderingOptimizationPlan:
    surfaces = max(0, int(surface_count))
    points = max(0, int(total_grid_points))
    if points >= 256**3 or surfaces >= 6:
        reduction = 0.70
        stride = 4
    elif points >= 128**3 or surfaces >= 3:
        reduction = 0.45
        stride = 2
    else:
        reduction = 0.0
        stride = 1
    # 4 bytes scalar + conservative marching-cubes working memory multiplier.
    est = points * 4 * max(1, surfaces) * 3
    pressure = _pressure_from_ratio(est / float(768 * 1024 * 1024))
    return SurfaceRenderingOptimizationPlan(
        surface_count=surfaces,
        total_grid_points=points,
        transparent=bool(transparent),
        depth_peeling_required=bool(transparent and surfaces > 0),
        decimation_target_reduction=float(reduction),
        normal_smoothing=True,
        scalar_lod_stride=int(stride),
        interactive_wireframe_preview=bool(points >= 128**3 or surfaces >= 3),
        memory_pressure=pressure,
    )


def build_image_export_quality_plan(
    *, scale: int = 4, transparent_background: bool = False, width: int = 1920, height: int = 1080
) -> ImageExportQualityPlan:
    clipped_scale = max(1, min(int(scale), int(EXPORT_IMAGE_SCALE_MAX)))
    w = max(1, int(width))
    h = max(1, int(height))
    pixels = w * h * clipped_scale * clipped_scale
    warnings: list[str] = []
    if int(scale) != clipped_scale:
        warnings.append(f"scale_clipped_to_{clipped_scale}")
    if pixels > 250_000_000:
        warnings.append("very_large_export")
    return ImageExportQualityPlan(
        width=w,
        height=h,
        scale=clipped_scale,
        transparent_background=bool(transparent_background),
        antialiasing_preset="publication_export" if clipped_scale >= 3 else "balanced",
        estimated_pixels=pixels,
        high_resolution=clipped_scale >= 3 or pixels >= 25_000_000,
        warnings=tuple(warnings),
    )


def memory_diagnostics_for_molecule(
    mol: Molecule,
    *,
    selected_atoms: Iterable[int] = (),
    label_count: int = 0,
) -> MemoryDiagnostics:
    atoms = len(mol.atoms)
    bonds = len(mol.bonds)
    selection = len({int(i) for i in selected_atoms if 0 <= int(i) < atoms})
    labels = max(0, int(label_count))
    base = estimate_molecule_geometry_bytes(mol)
    overlay = selection * 192 + labels * 320
    estimated = int(base + overlay)
    # Molecule-level plans use a laptop-friendly soft budget; cache-level plans
    # use cache.max_estimated_bytes when available.
    pressure = _pressure_from_ratio(estimated / float(512 * 1024 * 1024))
    recs: list[str] = []
    if atoms >= 12_000:
        recs.append("use huge LOD for atoms/bonds")
    elif atoms >= 3_000:
        recs.append("use large LOD for atoms/bonds")
    if labels > 500:
        recs.append("limit labels during interaction")
    if selection > 500:
        recs.append("hide selection outline during camera interaction")
    return MemoryDiagnostics(atoms, bonds, selection, labels, estimated, pressure, tuple(recs))


def cache_memory_diagnostics(cache: DisplayGeometryCache | None) -> CacheMemoryDiagnostics:
    if cache is None:
        return CacheMemoryDiagnostics(0, 0, None, 0.0, 0, 0, 0, "normal", ())
    diag = cache.diagnostics()
    if diag.max_estimated_bytes:
        pressure = _pressure_from_ratio(float(diag.estimated_bytes) / float(diag.max_estimated_bytes))
    else:
        pressure = "normal"
    items = getattr(cache, "_items", {}) or {}
    summaries: list[str] = []
    for key, item in items.items():
        summaries.append(
            f"source={key.source_structure_id}; mode={key.crystal_display_mode}; "
            f"atoms={item.atom_count}; bonds={item.bond_count}; bytes={item.estimated_bytes}"
        )
    return CacheMemoryDiagnostics(
        entry_count=int(diag.entries),
        estimated_bytes=int(diag.estimated_bytes),
        max_estimated_bytes=diag.max_estimated_bytes,
        hit_rate=float(diag.hit_rate),
        hits=int(diag.hits),
        misses=int(diag.misses),
        evictions=int(diag.evictions),
        memory_pressure=pressure,
        entry_summaries=tuple(summaries),
    )


def build_rendering_quality_performance_plan(
    *,
    atom_count: int,
    bond_count: int,
    transparent_surface_count: int = 0,
    label_count: int = 0,
    export_scale: int = 4,
    background_rgb: Sequence[float] = (1.0, 1.0, 1.0),
    total_surface_grid_points: int | None = None,
) -> RenderingQualityPerformancePlan:
    atoms = max(0, int(atom_count))
    bonds = max(0, int(bond_count))
    lod = lod_level_for_counts(atoms, bonds)
    aa_preset_id = "interactive" if lod == "huge" else "balanced"
    aa = get_rendering_quality_preset(aa_preset_id) or RenderingQualityPreset(aa_preset_id, aa_preset_id.title())
    transparent = get_rendering_quality_preset("transparent_surface") or aa
    grid_points = int(total_surface_grid_points if total_surface_grid_points is not None else max(1, transparent_surface_count) * 96**3)
    selection = build_selection_highlight_plan(selected_count=min(atoms, max(1, atoms // 20)), atom_count=atoms)
    labels = build_label_readability_plan(background_rgb=background_rgb, label_count=label_count)
    surfaces = build_surface_rendering_optimization_plan(
        surface_count=transparent_surface_count,
        total_grid_points=grid_points,
        transparent=transparent_surface_count > 0,
    )
    export = build_image_export_quality_plan(scale=export_scale, transparent_background=transparent_surface_count > 0)
    # Avoid depending on Atom/Bond concrete fields for this rough memory plan.
    estimated = int(256 * atoms + 96 * bonds + max(0, label_count) * 320)
    pressure = _pressure_from_ratio(estimated / float(512 * 1024 * 1024))
    memory = MemoryDiagnostics(atoms, bonds, selection.selected_count, max(0, int(label_count)), estimated, pressure, ())
    return RenderingQualityPerformancePlan(lod, aa, transparent, selection, labels, surfaces, export, memory)


__all__ = [
    "CacheMemoryDiagnostics",
    "ImageExportQualityPlan",
    "LabelReadabilityPlan",
    "MemoryDiagnostics",
    "RenderingQualityPerformancePlan",
    "SelectionHighlightPlan",
    "SurfaceRenderingOptimizationPlan",
    "build_image_export_quality_plan",
    "build_label_readability_plan",
    "build_rendering_quality_performance_plan",
    "build_selection_highlight_plan",
    "build_surface_rendering_optimization_plan",
    "cache_memory_diagnostics",
    "memory_diagnostics_for_molecule",
]
