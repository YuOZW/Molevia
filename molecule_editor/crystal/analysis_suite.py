from __future__ import annotations

from dataclasses import dataclass
from math import asin, degrees
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.analysis import atom_positions, atomic_number, vdw_radius
from molecule_editor.crystal.void_grid import VoidSurfaceOptions, estimate_void_fraction
from molecule_editor.crystal.xrd import PowderXrdOptions, compute_powder_xrd_pattern


@dataclass(frozen=True)
class XrdPeakLabel:
    two_theta: float
    intensity: float
    hkl: str
    label: str
    d_spacing: float


@dataclass(frozen=True)
class ReferencePatternOverlay:
    reference_count: int
    matched_count: int
    rows: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class VoidAnalysisParameters:
    probe_radius: float = 1.2
    grid_resolution: int = 28
    threshold: float = 0.0
    surface_style: str = "surface"

    def clipped(self) -> "VoidAnalysisParameters":
        style = str(self.surface_style or "surface").strip().lower()
        if style not in {"surface", "mesh", "points", "transparent"}:
            style = "surface"
        return VoidAnalysisParameters(
            probe_radius=float(np.clip(float(self.probe_radius), 0.0, 5.0)),
            grid_resolution=int(np.clip(int(self.grid_resolution), 12, 96)),
            threshold=float(np.clip(float(self.threshold), -5.0, 5.0)),
            surface_style=style,
        )


@dataclass(frozen=True)
class MillerPlaneState:
    hkl: tuple[int, int, int]
    visible: bool
    label: str
    warning: str = ""


@dataclass(frozen=True)
class PolyhedraSelectionOptions:
    center_elements: tuple[str, ...] = ("*",)
    ligand_elements: tuple[str, ...] = ("*",)
    min_distance: float = 1.4
    max_distance: float = 3.1
    max_ligands: int = 12

    def clipped(self) -> "PolyhedraSelectionOptions":
        dmin = float(np.clip(float(self.min_distance), 0.0, 20.0))
        dmax = float(np.clip(float(self.max_distance), 0.0, 20.0))
        if dmax < dmin:
            dmin, dmax = dmax, dmin
        return PolyhedraSelectionOptions(
            center_elements=_normalize_element_patterns(self.center_elements),
            ligand_elements=_normalize_element_patterns(self.ligand_elements),
            min_distance=dmin,
            max_distance=dmax,
            max_ligands=int(np.clip(int(self.max_ligands), 4, 32)),
        )


@dataclass(frozen=True)
class PolyhedraTargetRecord:
    center_index: int
    center_element: str
    ligand_indices: tuple[int, ...]
    ligand_elements: tuple[str, ...]
    distances: tuple[float, ...]


@dataclass(frozen=True)
class MorphologyOptions:
    max_index: int = 3
    min_relative_area: float = 0.0

    def clipped(self) -> "MorphologyOptions":
        return MorphologyOptions(
            max_index=int(np.clip(int(self.max_index), 1, 8)),
            min_relative_area=float(np.clip(float(self.min_relative_area), 0.0, 100.0)),
        )


@dataclass(frozen=True)
class MorphologyFaceRecord:
    hkl: tuple[int, int, int]
    d_spacing: float
    relative_distance: float
    normal: tuple[float, float, float]
    label: str


def xrd_wavelength_presets() -> dict[str, float]:
    return {
        "Cu Kα": 1.5406,
        "Cu Kα1": 1.54056,
        "Mo Kα": 0.71073,
        "Co Kα": 1.78897,
        "Fe Kα": 1.93604,
        "Cr Kα": 2.28970,
        "Ag Kα": 0.56086,
    }


def label_xrd_peaks(pattern: Mapping[str, Any], *, min_intensity: float = 5.0, max_labels: int = 60) -> list[XrdPeakLabel]:
    labels: list[XrdPeakLabel] = []
    for peak in pattern.get("peaks") or []:
        intensity = float(peak.get("relative_intensity", peak.get("intensity", 0.0)) or 0.0)
        if intensity < float(min_intensity):
            continue
        hkl = str(peak.get("hkl", ""))
        two_theta = float(peak.get("two_theta", 0.0) or 0.0)
        d_spacing = float(peak.get("d", 0.0) or 0.0)
        labels.append(XrdPeakLabel(two_theta=two_theta, intensity=intensity, hkl=hkl, label=f"{hkl} {intensity:.0f}%", d_spacing=d_spacing))
    labels.sort(key=lambda item: (-item.intensity, item.two_theta))
    return labels[: max(0, int(max_labels))]


def reference_pattern_overlay(pattern: Mapping[str, Any], reference_peaks: Sequence[Mapping[str, Any]], *, tolerance: float = 0.15) -> ReferencePatternOverlay:
    observed = [float(p.get("two_theta", 0.0) or 0.0) for p in pattern.get("peaks") or []]
    rows: list[dict[str, Any]] = []
    matched = 0
    for ref in reference_peaks:
        tt = float(ref.get("two_theta", 0.0) or 0.0)
        nearest = min(observed, key=lambda val: abs(val - tt)) if observed else None
        delta = abs(float(nearest) - tt) if nearest is not None else None
        is_match = bool(delta is not None and delta <= float(tolerance))
        if is_match:
            matched += 1
        rows.append(
            {
                "two_theta": tt,
                "intensity": float(ref.get("intensity", 0.0) or 0.0),
                "label": str(ref.get("label", ref.get("hkl", "")) or ""),
                "nearest_observed_two_theta": nearest,
                "delta_two_theta": delta,
                "matched": is_match,
            }
        )
    return ReferencePatternOverlay(reference_count=len(reference_peaks), matched_count=matched, rows=tuple(rows))


def build_void_parameter_state(estimate: Mapping[str, Any], options: VoidAnalysisParameters | None = None) -> dict[str, Any]:
    opts = (options or VoidAnalysisParameters()).clipped()
    state = {
        "probe_radius": opts.probe_radius,
        "grid_resolution": opts.grid_resolution,
        "threshold": opts.threshold,
        "surface_style": opts.surface_style,
        "available": bool(estimate.get("available", False)),
        "message": str(estimate.get("message", "")),
    }
    if estimate.get("available"):
        state.update(
            {
                "void_fraction": float(estimate.get("void_fraction", 0.0) or 0.0),
                "void_fraction_percent": 100.0 * float(estimate.get("void_fraction", 0.0) or 0.0),
                "void_voxels": int(estimate.get("void_voxels", 0) or 0),
                "total_voxels": int(estimate.get("total_voxels", 0) or 0),
            }
        )
    return state


def _parse_hkl(value: str | Sequence[int]) -> tuple[int, int, int]:
    if isinstance(value, str):
        cleaned = value.replace(",", " ").replace("(", " ").replace(")", " ")
        parts = [p for p in cleaned.split() if p]
        if len(parts) != 3:
            raise ValueError("hkl must contain exactly three integers")
        return tuple(int(p) for p in parts)  # type: ignore[return-value]
    if len(value) != 3:
        raise ValueError("hkl must contain exactly three integers")
    return (int(value[0]), int(value[1]), int(value[2]))


def miller_plane_state_from_hkl(value: str | Sequence[int]) -> MillerPlaneState:
    try:
        hkl = _parse_hkl(value)
    except Exception as exc:
        return MillerPlaneState((0, 0, 0), False, "(0 0 0)", str(exc))
    label = f"({hkl[0]} {hkl[1]} {hkl[2]})"
    if hkl == (0, 0, 0):
        return MillerPlaneState(hkl, False, label, "h, k, l の少なくとも1つを非ゼロにしてください。")
    return MillerPlaneState(hkl, True, label, "")


def _normalize_element_patterns(values: str | Iterable[str]) -> tuple[str, ...]:
    if isinstance(values, str):
        tokens = [t.strip() for t in values.replace(";", ",").replace(" ", ",").split(",")]
    else:
        tokens = [str(t).strip() for t in values]
    out = tuple(t for t in tokens if t)
    return out or ("*",)


def _element_matches(symbol: str, patterns: Sequence[str]) -> bool:
    return "*" in patterns or str(symbol) in set(patterns)


def plan_polyhedra_targets(mol: Molecule, options: PolyhedraSelectionOptions | None = None) -> list[PolyhedraTargetRecord]:
    opts = (options or PolyhedraSelectionOptions()).clipped()
    if not mol.atoms:
        return []
    pos = atom_positions(mol)
    records: list[PolyhedraTargetRecord] = []
    for center_idx, atom in enumerate(mol.atoms):
        if not _element_matches(atom.symbol, opts.center_elements):
            continue
        distances = np.linalg.norm(pos - pos[center_idx][None, :], axis=1)
        candidates = [
            (idx, float(distances[idx]))
            for idx, ligand in enumerate(mol.atoms)
            if idx != center_idx
            and _element_matches(ligand.symbol, opts.ligand_elements)
            and opts.min_distance <= float(distances[idx]) <= opts.max_distance
        ]
        candidates.sort(key=lambda item: item[1])
        candidates = candidates[: opts.max_ligands]
        if len(candidates) < 4:
            continue
        ligand_indices = tuple(idx for idx, _dist in candidates)
        ligand_elements = tuple(mol.atoms[idx].symbol for idx in ligand_indices)
        distances_tuple = tuple(float(dist) for _idx, dist in candidates)
        records.append(
            PolyhedraTargetRecord(
                center_index=center_idx,
                center_element=atom.symbol,
                ligand_indices=ligand_indices,
                ligand_elements=ligand_elements,
                distances=distances_tuple,
            )
        )
    return records


def build_bfdh_morphology_faces(mol: Molecule, options: MorphologyOptions | None = None) -> list[MorphologyFaceRecord]:
    opts = (options or MorphologyOptions()).clipped()
    if not mol.metadata.get("crystal_view"):
        return []
    matrix = np.asarray((mol.metadata.get("crystal_unit_cell") or {}).get("frac_to_cart") or [], dtype=np.float64)
    if matrix.shape != (3, 3):
        return []
    try:
        rec = np.linalg.inv(matrix).T
    except Exception:
        return []
    raw: list[tuple[tuple[int, int, int], float, np.ndarray]] = []
    m = opts.max_index
    for h in range(0, m + 1):
        for k in range(0, m + 1):
            for l in range(0, m + 1):
                if h == k == l == 0:
                    continue
                g = h * rec[0] + k * rec[1] + l * rec[2]
                gnorm = float(np.linalg.norm(g))
                if gnorm < 1.0e-12:
                    continue
                d = 1.0 / gnorm
                normal = g / gnorm
                raw.append(((h, k, l), d, normal))
    if not raw:
        return []
    max_d = max(item[1] for item in raw) or 1.0
    faces: list[MorphologyFaceRecord] = []
    for hkl, d, normal in sorted(raw, key=lambda item: item[1], reverse=True):
        rel = 100.0 * d / max_d
        if rel < opts.min_relative_area:
            continue
        faces.append(MorphologyFaceRecord(hkl=hkl, d_spacing=float(d), relative_distance=float(rel), normal=tuple(float(x) for x in normal), label=f"({hkl[0]} {hkl[1]} {hkl[2]})"))
    return faces


def build_crystal_analysis_suite_summary(mol: Molecule) -> str:
    xrd = compute_powder_xrd_pattern(mol, PowderXrdOptions())
    xrd_labels = label_xrd_peaks(xrd, min_intensity=10.0, max_labels=8)
    void_est = estimate_void_fraction(mol, VoidSurfaceOptions())
    void_state = build_void_parameter_state(void_est, VoidAnalysisParameters())
    miller = miller_plane_state_from_hkl((1, 0, 0))
    poly = plan_polyhedra_targets(mol, PolyhedraSelectionOptions())
    morph = build_bfdh_morphology_faces(mol, MorphologyOptions())
    lines = [
        "Crystal analysis suite",
        "=" * 32,
        f"Powder XRD: {len(xrd.get('peaks') or [])} peaks; {len(xrd_labels)} labels",
        f"Void: {void_state.get('void_fraction_percent', 0.0):.2f}% estimated free grid points" if void_state.get("available") else f"Void: {void_state.get('message', 'unavailable')}",
        f"Miller: default plane {miller.label}",
        f"Polyhedra: {len(poly)} center candidates",
        f"Morphology: {len(morph)} BFDH faces",
    ]
    return "\n".join(lines)
