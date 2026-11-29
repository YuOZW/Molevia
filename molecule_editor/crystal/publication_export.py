from __future__ import annotations

"""Publication-oriented crystal figure export helpers.

This module is intentionally GUI-neutral.  It prepares serializable export
plans, temporary metadata used by the renderer, and lightweight SVG previews.
The actual PNG rasterization is delegated to the view object so existing VTK
export quality code remains the single rendering path.
"""

from dataclasses import asdict, dataclass, field
from html import escape
import json
from math import isfinite
from pathlib import Path
from typing import Any, Mapping

from molecule_editor.config.constants import EXPORT_IMAGE_SCALE_MAX
from molecule_editor.core.models import Molecule


_EXPORT_METADATA_KEYS: tuple[str, ...] = (
    "crystal_cell_frame_style",
    "crystal_contact_label_style",
    "crystal_atom_label_style",
    "crystal_ellipsoid_style",
    "crystal_packing_diagram_preset",
    "crystal_publication_export_settings",
    "crystal_publication_export_plan",
    "crystal_view_axis",
    "crystal_view_axis_plan",
)


@dataclass(frozen=True)
class CrystalFigureExportSettings:
    """User-facing settings for publication crystal figure export."""

    width: int = 2400
    height: int = 1800
    scale: int = 4
    transparent_background: bool = True
    file_format: str = "png"
    view_axis: str | None = "c"
    cell_frame_style: str = "thin_black"
    contact_label_style: str = "distance_angle_symmetry"
    atom_label_style: str = "element_index"
    ellipsoid_style: str = "translucent"
    packing_diagram_preset: str = "unit_cell"
    include_contact_labels: bool = True
    include_atom_labels: bool = True
    include_ellipsoids: bool = False
    background: str = "transparent"
    width_mm: float | None = None
    height_mm: float | None = None
    dpi: int = 600
    margin_mm: float = 3.0
    font_size_pt: float = 8.0
    line_width_pt: float = 0.5
    extra: Mapping[str, Any] = field(default_factory=dict)

    def clipped(self) -> "CrystalFigureExportSettings":
        fmt = str(self.file_format or "png").lower().lstrip(".")
        if fmt not in {"png", "svg"}:
            fmt = "png"
        axis = str(self.view_axis or "").lower()[:1] or None
        if axis not in {"a", "b", "c", None}:
            axis = "c"
        width = max(320, min(16000, int(self.width)))
        height = max(240, min(16000, int(self.height)))
        scale = max(1, min(int(self.scale), int(EXPORT_IMAGE_SCALE_MAX)))
        bg = "transparent" if self.transparent_background else str(self.background or "white")
        dimensions = [self.width_mm, self.height_mm]
        if any(value is not None and (not isfinite(float(value)) or float(value) <= 0) for value in dimensions):
            raise ValueError("Figure dimensions in mm must be finite and positive.")
        dpi = max(72, min(2400, int(self.dpi)))
        if not all(isfinite(float(value)) for value in (self.margin_mm, self.font_size_pt, self.line_width_pt)):
            raise ValueError("Figure annotation dimensions must be finite.")
        return CrystalFigureExportSettings(
            width=width,
            height=height,
            scale=scale,
            transparent_background=bool(self.transparent_background),
            file_format=fmt,
            view_axis=axis,
            cell_frame_style=str(self.cell_frame_style or "thin_black"),
            contact_label_style=str(self.contact_label_style or "distance_angle_symmetry"),
            atom_label_style=str(self.atom_label_style or "element_index"),
            ellipsoid_style=str(self.ellipsoid_style or "translucent"),
            packing_diagram_preset=str(self.packing_diagram_preset or "unit_cell"),
            include_contact_labels=bool(self.include_contact_labels),
            include_atom_labels=bool(self.include_atom_labels),
            include_ellipsoids=bool(self.include_ellipsoids),
            background=bg,
            width_mm=None if self.width_mm is None else float(self.width_mm),
            height_mm=None if self.height_mm is None else float(self.height_mm),
            dpi=dpi,
            margin_mm=max(0.0, float(self.margin_mm)),
            font_size_pt=max(1.0, float(self.font_size_pt)),
            line_width_pt=max(0.05, float(self.line_width_pt)),
            extra=dict(self.extra or {}),
        )

    def as_dict(self) -> dict[str, Any]:
        return asdict(self.clipped())

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "CrystalFigureExportSettings":
        if not isinstance(data, Mapping):
            return cls()
        return cls(
            width=int(data.get("width", 2400)),
            height=int(data.get("height", 1800)),
            scale=int(data.get("scale", 4)),
            transparent_background=bool(data.get("transparent_background", True)),
            file_format=str(data.get("file_format", "png")),
            view_axis=data.get("view_axis"),
            cell_frame_style=str(data.get("cell_frame_style", "thin_black")),
            contact_label_style=str(data.get("contact_label_style", "distance_angle_symmetry")),
            atom_label_style=str(data.get("atom_label_style", "element_index")),
            ellipsoid_style=str(data.get("ellipsoid_style", "translucent")),
            packing_diagram_preset=str(data.get("packing_diagram_preset", "unit_cell")),
            include_contact_labels=bool(data.get("include_contact_labels", True)),
            include_atom_labels=bool(data.get("include_atom_labels", True)),
            include_ellipsoids=bool(data.get("include_ellipsoids", False)),
            background=str(data.get("background", "transparent")),
            width_mm=data.get("width_mm"),
            height_mm=data.get("height_mm"),
            dpi=int(data.get("dpi", 600)),
            margin_mm=float(data.get("margin_mm", 3.0)),
            font_size_pt=float(data.get("font_size_pt", 8.0)),
            line_width_pt=float(data.get("line_width_pt", 0.5)),
            extra=dict(data.get("extra") or {}) if isinstance(data.get("extra"), Mapping) else {},
        ).clipped()

    def pixel_dimensions(self, *, aspect: float | None = None) -> tuple[int, int]:
        """Return completed outside dimensions, preserving a single-mm-side aspect."""
        ratio = float(aspect or (self.width / self.height))
        if not isfinite(ratio) or ratio <= 0:
            raise ValueError("Figure aspect ratio must be positive.")
        width = self.width if self.width_mm is None else round(self.width_mm / 25.4 * self.dpi)
        height = self.height if self.height_mm is None else round(self.height_mm / 25.4 * self.dpi)
        if self.width_mm is not None and self.height_mm is None:
            height = round(width / ratio)
        elif self.height_mm is not None and self.width_mm is None:
            width = round(height * ratio)
        if min(width, height) < 1 or max(width, height) > 16000 or width * height > 100_000_000:
            raise ValueError("Figure output exceeds the supported pixel dimensions.")
        return int(width), int(height)


@dataclass(frozen=True)
class PublicationExportRestoreState:
    previous_values: Mapping[str, Any] = field(default_factory=dict)
    missing_keys: tuple[str, ...] = ()


@dataclass(frozen=True)
class PublicationCrystalFigurePlan:
    output_path: str
    file_format: str
    width: int
    height: int
    scale: int
    transparent_background: bool
    view_axis: str | None
    view_axis_plan: Mapping[str, Any] | None
    cell_frame_style: str
    contact_label_style: str
    atom_label_style: str
    ellipsoid_style: str
    packing_diagram_preset: str
    include_contact_labels: bool
    include_atom_labels: bool
    include_ellipsoids: bool
    estimated_pixels: int
    warnings: tuple[str, ...] = ()
    dpi: int = 600
    margin_mm: float = 3.0
    font_size_pt: float = 8.0
    line_width_pt: float = 0.5

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["view_axis_plan"] = dict(self.view_axis_plan) if isinstance(self.view_axis_plan, Mapping) else None
        data["warnings"] = list(self.warnings)
        return data


def default_publication_crystal_export_settings() -> CrystalFigureExportSettings:
    return CrystalFigureExportSettings()


def build_publication_crystal_figure_plan(
    mol: Molecule,
    output_path: str | Path,
    settings: CrystalFigureExportSettings | Mapping[str, Any] | None = None,
) -> PublicationCrystalFigurePlan:
    opts = settings if isinstance(settings, CrystalFigureExportSettings) else CrystalFigureExportSettings.from_dict(settings)
    opts = opts.clipped()
    path = Path(output_path)
    fmt = path.suffix.lower().lstrip(".") or opts.file_format
    if fmt not in {"png", "svg"}:
        fmt = opts.file_format
    view_plan = None
    warnings: list[str] = []
    if opts.view_axis:
        try:
            from molecule_editor.crystal.packing_workflow import build_view_along_axis_plan

            view_plan = build_view_along_axis_plan(mol, opts.view_axis).as_dict()
        except Exception as exc:
            warnings.append(f"view_axis_plan_unavailable: {exc}")
    if not bool(mol.metadata.get("crystal_view") or mol.metadata.get("crystal_structure") or str(mol.source_format).lower() == "cif"):
        warnings.append("molecule_is_not_marked_as_crystal")
    width, height = opts.pixel_dimensions()
    return PublicationCrystalFigurePlan(
        output_path=str(path),
        file_format=fmt,
        width=width,
        height=height,
        scale=opts.scale,
        transparent_background=bool(opts.transparent_background and fmt == "png"),
        view_axis=opts.view_axis,
        view_axis_plan=view_plan,
        cell_frame_style=opts.cell_frame_style,
        contact_label_style=opts.contact_label_style,
        atom_label_style=opts.atom_label_style,
        ellipsoid_style=opts.ellipsoid_style,
        packing_diagram_preset=opts.packing_diagram_preset,
        include_contact_labels=opts.include_contact_labels,
        include_atom_labels=opts.include_atom_labels,
        include_ellipsoids=opts.include_ellipsoids,
        estimated_pixels=width * height,
        warnings=tuple(warnings),
        dpi=opts.dpi,
        margin_mm=opts.margin_mm,
        font_size_pt=opts.font_size_pt,
        line_width_pt=opts.line_width_pt,
    )


def apply_publication_export_settings_to_molecule(
    mol: Molecule,
    settings: CrystalFigureExportSettings | Mapping[str, Any] | None = None,
) -> PublicationExportRestoreState:
    opts = settings if isinstance(settings, CrystalFigureExportSettings) else CrystalFigureExportSettings.from_dict(settings)
    opts = opts.clipped()
    previous: dict[str, Any] = {}
    missing: list[str] = []
    for key in _EXPORT_METADATA_KEYS:
        if key in mol.metadata:
            previous[key] = mol.metadata[key]
        else:
            missing.append(key)
    mol.metadata["crystal_cell_frame_style"] = opts.cell_frame_style
    mol.metadata["crystal_contact_label_style"] = opts.contact_label_style
    mol.metadata["crystal_atom_label_style"] = opts.atom_label_style
    mol.metadata["crystal_ellipsoid_style"] = opts.ellipsoid_style
    mol.metadata["crystal_packing_diagram_preset"] = opts.packing_diagram_preset
    mol.metadata["crystal_publication_export_settings"] = opts.as_dict()
    if opts.view_axis:
        try:
            from molecule_editor.crystal.packing_workflow import store_view_along_axis

            store_view_along_axis(mol, opts.view_axis)
        except Exception:
            mol.metadata["crystal_view_axis"] = opts.view_axis
    return PublicationExportRestoreState(previous_values=previous, missing_keys=tuple(missing))


def restore_publication_export_settings(mol: Molecule, state: PublicationExportRestoreState | Mapping[str, Any]) -> None:
    if isinstance(state, Mapping):
        state = PublicationExportRestoreState(
            previous_values=dict(state.get("previous_values") or {}),
            missing_keys=tuple(str(x) for x in state.get("missing_keys") or ()),
        )
    for key in state.missing_keys:
        mol.metadata.pop(key, None)
    for key, value in dict(state.previous_values).items():
        mol.metadata[key] = value


def export_publication_crystal_png(
    view: Any,
    mol: Molecule,
    output_path: str | Path,
    settings: CrystalFigureExportSettings | Mapping[str, Any] | None = None,
) -> PublicationCrystalFigurePlan:
    plan = build_publication_crystal_figure_plan(mol, output_path, settings)
    if plan.file_format != "png":
        raise ValueError("PNG export helper requires a .png output path or file_format='png'.")
    restore = apply_publication_export_settings_to_molecule(mol, settings)
    try:
        if not hasattr(view, "save_png"):
            raise TypeError("view object must provide save_png(path, transparent=..., scale=...).")
        view.save_png(str(output_path), transparent=plan.transparent_background, scale=plan.scale)
        mol.metadata["crystal_publication_export_plan"] = plan.as_dict()
        return plan
    finally:
        restore_publication_export_settings(mol, restore)


def build_publication_crystal_svg(plan: PublicationCrystalFigurePlan | Mapping[str, Any]) -> str:
    if isinstance(plan, Mapping):
        plan = PublicationCrystalFigurePlan(**{**plan, "warnings": tuple(plan.get("warnings") or ())})  # type: ignore[arg-type]
    bg = "none" if plan.transparent_background else "white"
    details = [
        "Molevia publication crystal figure",
        f"view axis: {plan.view_axis or 'current'}",
        f"packing preset: {plan.packing_diagram_preset}",
        f"cell frame: {plan.cell_frame_style}",
        f"atom labels: {plan.atom_label_style}",
        f"contact labels: {plan.contact_label_style}",
        f"ellipsoids: {plan.ellipsoid_style}",
    ]
    width = max(320, int(plan.width))
    height = max(240, int(plan.height))
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'  <rect width="100%" height="100%" fill="{bg}"/>',
        '  <g font-family="Arial, sans-serif" font-size="32" fill="black">',
    ]
    y = 60
    for detail in details:
        lines.append(f'    <text x="60" y="{y}">{escape(detail)}</text>')
        y += 46
    lines.extend(["  </g>", "</svg>"])
    return "\n".join(lines) + "\n"


def write_publication_crystal_svg(
    output_path: str | Path,
    plan: PublicationCrystalFigurePlan | Mapping[str, Any],
) -> Path:
    path = Path(output_path)
    path.write_text(build_publication_crystal_svg(plan), encoding="utf-8")
    return path


def save_publication_export_settings(settings: CrystalFigureExportSettings, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(settings.clipped().as_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return target


def load_publication_export_settings(path: str | Path) -> CrystalFigureExportSettings:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return CrystalFigureExportSettings.from_dict(data if isinstance(data, Mapping) else {})
