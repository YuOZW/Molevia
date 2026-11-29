"""Versioned publication comparisons composed from existing crystal scenes."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from math import isfinite
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from molecule_editor.config.constants import CRYSTAL_COMPARISON_SUFFIX
from molecule_editor.crystal.analysis_layers import describe_analysis_layers, validate_energy_scales
from molecule_editor.crystal.external_field_display import (
    crystal_fields, field_quantity_label, field_range, shared_field_legends, validate_shared_field_ranges,
    verified_hirshfeld,
)
from molecule_editor.crystal.publication_export import CrystalFigureExportSettings
from molecule_editor.crystal.scene_storage import _decoded, _encoded, _write_scene_bytes, decode_crystal_scene
from molecule_editor.version import APP_VERSION_LABEL

COMPARISON_SUFFIX = CRYSTAL_COMPARISON_SUFFIX
COMPARISON_FILTER = f"結晶比較 (*{COMPARISON_SUFFIX})"
COMPARISON_FORMAT = "molevia-crystal-comparison"
COMPARISON_SCHEMA_VERSION = 1


def comparison_parallel_scale(height_px: int, dpi: int, angstrom_per_mm: float) -> float:
    if height_px <= 0 or dpi <= 0 or not isfinite(angstrom_per_mm) or angstrom_per_mm <= 0:
        raise ValueError("共通倍率、描画範囲、解像度は正でなければなりません。")
    return height_px * 25.4 / dpi * angstrom_per_mm / 2


@dataclass(frozen=True)
class ComparisonPanel:
    title: str
    scene: bytes
    independent_camera: Mapping[str, Any] | None = None

    def molecule(self, path: Path):
        return decode_crystal_scene(self.scene, path)


@dataclass(frozen=True)
class CrystalComparison:
    panels: tuple[ComparisonPanel, ...]
    angstrom_per_mm: float | None = None
    sync_cameras: bool = False
    view_mode: str = "panels"
    active_panel: int = 0
    fit: Mapping[str, Any] | None = None
    caption_override: str | None = None
    export: CrystalFigureExportSettings = field(default_factory=lambda: CrystalFigureExportSettings(
        width_mm=176, height_mm=105, dpi=300, view_axis=None, transparent_background=False,
    ))
    field_ranges: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    energy_scales: Mapping[str, float] = field(default_factory=dict)


def _validate_layout(comparison: CrystalComparison) -> None:
    if not 2 <= len(comparison.panels) <= 4:
        raise ValueError("結晶比較には2〜4枚のパネルが必要です。")
    if comparison.view_mode not in {"panels", "overlay", "alternate"}:
        raise ValueError("未対応の結晶比較表示です。")
    if type(comparison.active_panel) is not int or not 0 <= comparison.active_panel < len(comparison.panels):
        raise ValueError("選択中のパネル番号が範囲外です。")
    if comparison.angstrom_per_mm is not None:
        comparison_parallel_scale(1, 1, comparison.angstrom_per_mm)
    if comparison.caption_override is not None and not isinstance(comparison.caption_override, str):
        raise ValueError("図説明の形式が正しくありません。")
    validate_shared_field_ranges(comparison.field_ranges)
    validate_energy_scales(comparison.energy_scales)


def comparison_snapshot(comparison: CrystalComparison) -> bytes:
    _validate_layout(comparison)
    return _encoded({
        "format": COMPARISON_FORMAT, "schema_version": COMPARISON_SCHEMA_VERSION, "application_version": APP_VERSION_LABEL,
        "panels": [{"title": panel.title, "scene": _decoded(panel.scene), "independent_camera": panel.independent_camera}
                   for panel in comparison.panels],
        "angstrom_per_mm": comparison.angstrom_per_mm, "sync_cameras": comparison.sync_cameras,
        "view_mode": comparison.view_mode, "active_panel": comparison.active_panel,
        "fit": comparison.fit, "caption_override": comparison.caption_override, "export": comparison.export.as_dict(),
        "field_ranges": comparison.field_ranges,
        "energy_scales": comparison.energy_scales,
    })


def read_crystal_comparison(path: str | Path) -> CrystalComparison:
    path = Path(path)
    try:
        payload = json.loads(path.read_bytes())
        if not isinstance(payload, dict) or payload.get("format") != COMPARISON_FORMAT:
            raise ValueError("結晶比較ファイルを指定してください。")
        version = payload.get("schema_version")
        if type(version) is not int or version != COMPARISON_SCHEMA_VERSION:
            raise ValueError("この結晶比較ファイルの版に対応していません。")
        panels = tuple(ComparisonPanel(item["title"], _encoded(item["scene"]), item.get("independent_camera")) for item in payload["panels"])
        comparison = CrystalComparison(
            panels, payload.get("angstrom_per_mm"), payload.get("sync_cameras", False),
            payload.get("view_mode", "panels"), payload.get("active_panel", 0),
            payload.get("fit"), payload.get("caption_override"),
            CrystalFigureExportSettings.from_dict(payload.get("export")),
            validate_shared_field_ranges(payload.get("field_ranges", {})),
            validate_energy_scales(payload.get("energy_scales", {})),
        )
        _validate_layout(comparison)
        if type(comparison.sync_cameras) is not bool or any(
            not isinstance(panel.title, str) or panel.independent_camera is not None and not isinstance(panel.independent_camera, dict)
            for panel in panels
        ):
            raise ValueError("パネルの設定を読み取れません。")
        if comparison.fit is not None and not isinstance(comparison.fit, dict):
            raise ValueError("保存された原子対応を読み取れません。")
        for panel in panels:
            panel.molecule(path)
        return comparison
    except (TypeError, KeyError, UnicodeDecodeError, OverflowError) as exc:
        raise ValueError("結晶比較ファイルに読み取れない設定があります。") from exc


def write_crystal_comparison(path: str | Path, comparison: CrystalComparison) -> Path:
    target = Path(path)
    if target.suffix.lower() != COMPARISON_SUFFIX:
        target = target.with_name(target.name + COMPARISON_SUFFIX)
    _write_scene_bytes(target, comparison_snapshot(comparison))
    return target


def _camera_description(molecule) -> str:
    camera = molecule.metadata.get("crystal_scene_camera") or {}
    axis = molecule.metadata.get("crystal_view_axis_plan") or {}
    if not all(key in camera for key in ("position", "focal_point")):
        return "視点の記録なし"
    direction = np.asarray(camera["position"], dtype=float) - np.asarray(camera["focal_point"], dtype=float)
    norm = float(np.linalg.norm(direction))
    if not norm:
        return "視点の方向は未定義"
    direction /= norm
    projection = "正投影" if camera.get("parallel_projection") else "透視投影"
    if "camera_direction" in axis and np.allclose(direction, axis["camera_direction"], atol=1e-6):
        return f"{axis.get('label', axis.get('indices'))}、{projection}"
    return f"Cartesian視線 ({direction[0]:.3f}, {direction[1]:.3f}, {direction[2]:.3f})、{projection}"


def describe_crystal_panel(title: str, molecule) -> str:
    from molecule_editor.crystal.component_roles import effective_component_roles
    from molecule_editor.crystal.figure_geometry import evaluate_geometry_annotation
    from molecule_editor.crystal.figure_state import resolve_figure_presentation

    metadata = molecule.metadata
    state = metadata.get("crystal_figure_state") or {}
    view = metadata.get("crystal_scene_view") or {}
    presentation = resolve_figure_presentation(molecule)
    source = molecule.metadata.get("crystal_structure")
    source_name = getattr(source, "name", molecule.name)
    parts = [f"{title}（{source_name}）。{_camera_description(molecule)}"]
    bounds = metadata.get("crystal_fractional_bounds") or metadata.get("crystal_cell_ranges")
    if bounds:
        parts.append(f"表示範囲 {bounds}")
    ellipsoids = presentation and "Ellipsoid" in presentation.styles.values()
    if ellipsoids or (view.get("overlays") or {}).get("ellipsoid_visible"):
        parts.append(f"原子変位楕円体 {view.get('ellipsoid_probability', 50)}%")
    if presentation:
        hydrogen = {i for i, atom in enumerate(molecule.atoms) if atom.symbol in {"H", "D"}}
        if hydrogen:
            shown = len(hydrogen & presentation.visible)
            parts.append(f"H表示 {shown}/{len(hydrogen)}（{state.get('hydrogen_mode', 'all')}）")
        contacts = presentation.contacts or ()
        role_totals: dict[tuple[str, str], list[int]] = {}
        if state.get("component_roles"):
            for role in effective_component_roles(molecule, state).values():
                indices = set(role["indices"])
                shown = len(indices & presentation.visible)
                counts = role_totals.setdefault((role["role"], role["label"]), [0, 0, 0])
                counts[0 if shown == len(indices) else 1 if shown else 2] += 1
        for (role, label), counts in sorted(role_totals.items()):
            parts.append(f"{label}（{role}）表示 {counts[0]}、一部表示 {counts[1]}、省略 {counts[2]}分子")
        for source, label in (("cif_reported", "CIF報告接触"), ("geometry_candidate", "幾何候補"), ("user_added", "手動接触")):
            count = sum(row.get("source") == source for row in contacts)
            if count:
                parts.append(f"{label}の破線 {count}件")
        symmetry = sorted({row["symmetry_code"] for row in contacts if row.get("symmetry_code")})
        if symmetry:
            parts.append(f"対称コード {', '.join(symmetry)}")
    disorder = state.get("disorder") or metadata.get("crystal_disorder_display_model")
    if disorder:
        parts.append(f"disorder表示 {disorder}")
    occupancy = state.get("occupancy_filter")
    if occupancy:
        unknown = "占有率不明を含む" if occupancy.get("include_unknown") else "占有率不明を省略"
        parts.append(f"占有率 {occupancy.get('minimum', 0):g}〜{occupancy.get('maximum', 1):g}、{unknown}")
    for row in state.get("geometry_annotations") or ():
        evaluated = evaluate_geometry_annotation(molecule, row)
        text = evaluated.get("text")
        if text:
            parts.append(str(text))
        definition = row.get("twist_definition") if row.get("kind") == "projected_twist" else row.get("definition")
        if definition:
            parts.append(str(definition))
    parts.extend(describe_crystal_fields(molecule))
    return "。".join(parts) + "。"


def describe_crystal_fields(molecule):
    descriptions = []
    for layer in crystal_fields(molecule):
        display = layer["display"]
        if not display["visible"]:
            continue
        isovalue = display.get("isovalue")
        iso = f"{isovalue:g}" if isovalue is not None else "不明"
        bounds = field_range(layer)
        range_text = f"、個別値範囲 {bounds[0]:g}〜{bounds[1]:g}" if bounds else ""
        source = layer["source"]
        provenance = "、".join(f"{key}={value}" for key, value in layer["provenance"].items()
                               if value not in (None, "", "unknown"))
        attribution = f"、{provenance}" if provenance else ""
        descriptions.append(f"{layer['name']} [{source['format']}] {field_quantity_label(layer)}、等値値 {iso}"
                            f"{range_text}、出典 {Path(source['path']).name}{attribution}、SHA-256 {source['sha256']}")
        if verified_hirshfeld(layer):
            descriptions.append(describe_hirshfeld(layer))
    return descriptions


def describe_hirshfeld(layer):
    analysis = verified_hirshfeld(layer)
    manifest, fingerprint = analysis["manifest"], analysis["fingerprint"]
    selection = analysis["selection"]
    pairs = fingerprint["pairs"]
    if selection["pair"] is not None:
        pairs = [pair for pair in pairs if [pair["inside"], pair["outside"]] == selection["pair"]]
    contributions = "、".join(f"{pair['inside']}→{pair['outside']} {pair['percent']:.3g}%" for pair in pairs)
    low, high = analysis["display_range"]
    resolution = manifest["resolution"]
    resolution_text = f"{resolution:g} Å" if type(resolution) in {int, float} else str(resolution)
    target = "、".join(" / ".join(map(str, json.loads(identifier)[1:])) for identifier in analysis["target_instances"])
    return (f"Hirshfeld fingerprint {layer['name']}。対象分子の原子像 {target}。"
            f"{manifest['software']} {manifest['software_version']}、密度モデル {manifest['density_model']}、"
            f"出典 {manifest['density_source']}、解像度 {resolution_text}。"
            f"d_norm {low:g}〜{high:g}（無次元）、vdW半径 {manifest['vdw_radii']['source']}。"
            f"元素対（内側→外側） {contributions or '集計なし'}、分母は全表面積 {fingerprint['total_area']:.5g} Å²、"
            f"未分類 {fingerprint['unclassified_area']:.5g} Å²、ビン範囲外 {fingerprint['outside_bins_area']:.5g} Å²、"
            f"d_norm 欠損 {fingerprint['d_norm_unavailable_area']:.5g} Å²。")


def comparison_caption(comparison: CrystalComparison, path: Path, *, legend=()) -> str:
    if comparison.caption_override is not None:
        return comparison.caption_override
    scale = (f"共通倍率 {comparison.angstrom_per_mm:g} Å/mm" if comparison.angstrom_per_mm is not None else "パネルごとに個別fit")
    lines = ["全パネルの横並び比較。" + scale + "。"]
    molecules = [panel.molecule(path) for panel in comparison.panels]
    lines.extend(describe_crystal_panel(panel.title, molecule) for panel, molecule in zip(comparison.panels, molecules))
    for panel, molecule in zip(comparison.panels, molecules):
        lines.extend(f"{panel.title} · {line}" for line in describe_analysis_layers(molecule, comparison.energy_scales))
    for entry in shared_field_legends(molecules, (panel.title for panel in comparison.panels), comparison.field_ranges):
        bounds = entry.scale.range
        lines.append(f"外部場の共通凡例 {entry.title}、値範囲 {bounds.vmin:g}〜{bounds.vmax:g}。")
    if comparison.fit:
        fit = comparison.fit.get("result") or {}
        if fit.get("evaluation_rmsd") is not None:
            lines.append(f"シーンに記録した剛体重ね合わせの評価RMSD {fit['evaluation_rmsd']:.4g} Å。")
    if legend:
        lines.append("凡例 " + "、".join(text for text, _ in legend) + "。")
    return "\n".join(lines)
