from __future__ import annotations

from dataclasses import dataclass, field
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

from molecule_editor.crystal.adp import summarize_adps
from molecule_editor.crystal.disorder import summarize_disorder
from molecule_editor.crystal.models import CifReadWarning, CrystalStructure


@dataclass(frozen=True)
class CifDiagnostic:
    severity: str
    code: str
    message: str
    section: str = "CIF"
    label: str = ""
    raw_tag: str = ""

    def as_dict(self) -> dict[str, str]:
        return {
            "severity": str(self.severity),
            "code": str(self.code),
            "message": str(self.message),
            "section": str(self.section),
            "label": str(self.label),
            "raw_tag": str(self.raw_tag),
        }


@dataclass(frozen=True)
class RawCifJumpTarget:
    code: str
    label: str
    line_number: int
    pattern: str
    section: str = "CIF"

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label,
            "line_number": int(self.line_number),
            "pattern": self.pattern,
            "section": self.section,
        }


@dataclass(frozen=True)
class CifDiagnosticsReport:
    name: str
    diagnostics: tuple[CifDiagnostic, ...]
    disorder_summary: Mapping[str, Any] = field(default_factory=dict)
    occupancy_summary: Mapping[str, Any] = field(default_factory=dict)
    special_position_summary: Mapping[str, Any] = field(default_factory=dict)
    symmetry_summary: Mapping[str, Any] = field(default_factory=dict)
    adp_summary: Mapping[str, Any] = field(default_factory=dict)
    short_contact_count: int = 0
    metal_coordination_count: int = 0
    polymeric_network: bool = False
    raw_jump_targets: tuple[RawCifJumpTarget, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "diagnostics": [d.as_dict() for d in self.diagnostics],
            "diagnostic_count": len(self.diagnostics),
            "disorder_summary": dict(self.disorder_summary),
            "occupancy_summary": dict(self.occupancy_summary),
            "special_position_summary": dict(self.special_position_summary),
            "symmetry_summary": dict(self.symmetry_summary),
            "adp_summary": dict(self.adp_summary),
            "short_contact_count": int(self.short_contact_count),
            "metal_coordination_count": int(self.metal_coordination_count),
            "polymeric_network": bool(self.polymeric_network),
            "raw_jump_targets": [j.as_dict() for j in self.raw_jump_targets],
        }


def _has_any(mapping: Mapping[str, Any], names: Iterable[str]) -> bool:
    keys = {str(k).lower() for k in mapping.keys()}
    return any(str(name).lower() in keys for name in names)


def warning_dicts(warnings: Sequence[CifReadWarning]) -> list[dict[str, str]]:
    return [w.__dict__.copy() for w in warnings]


_FORMULA_TOKEN_RE = re.compile(r"([A-Z][a-z]?|D)(?:\s*([0-9]+(?:\.[0-9]+)?))?")
_METALS = {
    "Li", "Na", "K", "Rb", "Cs", "Fr", "Be", "Mg", "Ca", "Sr", "Ba", "Ra",
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Y", "Zr", "Nb",
    "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "Hf", "Ta", "W", "Re", "Os", "Ir",
    "Pt", "Au", "Hg", "Al", "Ga", "In", "Tl", "Sn", "Pb", "Bi", "La", "Ce", "Pr",
    "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu",
}
_EXPECTED_VALENCE = {
    "H": 1,
    "B": 3,
    "C": 4,
    "N": 4,
    "O": 3,
    "F": 1,
    "P": 6,
    "S": 6,
    "Cl": 1,
    "Br": 1,
    "I": 1,
}
_COVALENT_RADII = {
    "H": 0.31,
    "C": 0.76,
    "N": 0.71,
    "O": 0.66,
    "F": 0.57,
    "P": 1.07,
    "S": 1.05,
    "Cl": 1.02,
    "Br": 1.20,
    "I": 1.39,
    "Zn": 1.22,
    "Cu": 1.22,
    "Fe": 1.24,
    "Ni": 1.21,
    "Co": 1.26,
    "Mn": 1.39,
    "Mg": 1.41,
    "Ca": 1.76,
}


def _parse_formula_counts(formula: Any) -> dict[str, float]:
    text = str(formula or "")
    # Ignore charge signs and punctuation but keep element/count pairs.
    counts: dict[str, float] = {}
    for match in _FORMULA_TOKEN_RE.finditer(text):
        symbol = match.group(1)
        if symbol == "D":
            symbol = "H"
        count_text = match.group(2)
        count = float(count_text) if count_text else 1.0
        counts[symbol] = counts.get(symbol, 0.0) + count
    return counts


def _site_records(crystal: CrystalStructure) -> list[dict[str, Any]]:
    return [
        {
            "label": site.label,
            "element": site.element,
            "frac": np.asarray(site.frac, dtype=float),
            "occupancy": float(site.occupancy),
            "disorder_assembly": site.disorder_assembly,
            "disorder_group": site.disorder_group,
            "adp_type": site.adp_type,
            "uiso": site.uiso,
            "uij": site.uij,
        }
        for site in crystal.sites_asym
    ]


def _occupancy_summary(crystal: CrystalStructure) -> dict[str, Any]:
    values = [float(getattr(site, "occupancy", 1.0) or 0.0) for site in crystal.sites_asym]
    partial = [site.label for site in crystal.sites_asym if 0.0 < float(site.occupancy) < 0.999]
    zero_or_negative = [site.label for site in crystal.sites_asym if float(site.occupancy) <= 0.0]
    overfull = [site.label for site in crystal.sites_asym if float(site.occupancy) > 1.001]
    return {
        "site_count": len(values),
        "partial_occupancy_sites": len(partial),
        "partial_labels": partial,
        "zero_or_negative_sites": len(zero_or_negative),
        "zero_or_negative_labels": zero_or_negative,
        "overfull_sites": len(overfull),
        "overfull_labels": overfull,
        "min_occupancy": min(values) if values else None,
        "max_occupancy": max(values) if values else None,
    }


def _special_position_summary(crystal: CrystalStructure) -> dict[str, Any]:
    candidates: list[str] = []
    for site in crystal.sites_asym:
        frac = np.asarray(site.frac, dtype=float)
        # Practical Mercury-style hint: atoms exactly on 0, 1/2, or 1 are often
        # on special positions. This is conservative and user-facing as a hint.
        near_special = [abs(float(v) - target) < 1.0e-5 for v in frac for target in (0.0, 0.5, 1.0)]
        if any(near_special) and len(crystal.symmetry_ops) > 1:
            candidates.append(site.label)
    return {"candidate_count": len(candidates), "candidate_labels": candidates[:24]}


def _symmetry_summary(crystal: CrystalStructure) -> dict[str, Any]:
    operations = [str(op.text) for op in crystal.symmetry_ops]
    return {
        "operation_count": len(operations),
        "space_group_name": crystal.space_group_name,
        "space_group_number": crystal.space_group_number,
        "operations": operations[:48],
    }


def _site_element_by_label(crystal: CrystalStructure) -> dict[str, str]:
    return {str(site.label): str(site.element) for site in crystal.sites_asym}


def _distance_threshold(element1: str, element2: str) -> float:
    r1 = _COVALENT_RADII.get(str(element1), 0.75)
    r2 = _COVALENT_RADII.get(str(element2), 0.75)
    return max(0.55, 0.62 * (r1 + r2))


def _short_contact_records(crystal: CrystalStructure) -> list[dict[str, Any]]:
    elements = _site_element_by_label(crystal)
    records: list[dict[str, Any]] = []
    for bond in crystal.geom_bonds:
        if bond.distance is None:
            continue
        e1 = elements.get(bond.label1, "")
        e2 = elements.get(bond.label2, "")
        threshold = _distance_threshold(e1, e2)
        if float(bond.distance) < threshold:
            records.append(
                {
                    "label1": bond.label1,
                    "label2": bond.label2,
                    "distance": float(bond.distance),
                    "threshold": float(threshold),
                    "symmetry_1": bond.site_symmetry_1,
                    "symmetry_2": bond.site_symmetry_2,
                }
            )
    for hb in crystal.geom_hbonds:
        if hb.distance_ha is not None and float(hb.distance_ha) < 1.05:
            records.append({"label1": hb.hydrogen, "label2": hb.acceptor, "distance": float(hb.distance_ha), "threshold": 1.05, "symmetry_2": hb.site_symmetry_acceptor})
    return records


def _is_non_identity_symmetry_suffix(value: Any) -> bool:
    text = str(value or "").strip()
    if not text or text in {".", "?", "1", "1_555", "1_565", "1_556"}:
        return False
    return True


def _polymeric_network_hint(crystal: CrystalStructure) -> bool:
    meta = crystal.metadata or {}
    formula = f"{meta.get('formula_sum', '')} {meta.get('formula_moiety', '')}".lower()
    if any(token in formula for token in ("polymer", "catena", "network", "mof")):
        return True
    return any(
        _is_non_identity_symmetry_suffix(getattr(bond, "site_symmetry_1", None)) or _is_non_identity_symmetry_suffix(getattr(bond, "site_symmetry_2", None))
        for bond in crystal.geom_bonds
    )


def _metal_coordination_records(crystal: CrystalStructure) -> list[dict[str, Any]]:
    elements = _site_element_by_label(crystal)
    records: list[dict[str, Any]] = []
    for bond in crystal.geom_bonds:
        e1 = elements.get(bond.label1, "")
        e2 = elements.get(bond.label2, "")
        if e1 in _METALS or e2 in _METALS:
            records.append({"label1": bond.label1, "label2": bond.label2, "element1": e1, "element2": e2, "distance": bond.distance})
    return records


def _unusual_valence_labels(crystal: CrystalStructure) -> list[str]:
    counts: dict[str, int] = {}
    elements = _site_element_by_label(crystal)
    for bond in crystal.geom_bonds:
        counts[bond.label1] = counts.get(bond.label1, 0) + 1
        counts[bond.label2] = counts.get(bond.label2, 0) + 1
    labels: list[str] = []
    for label, count in counts.items():
        element = elements.get(label, "")
        if element in _METALS:
            continue
        max_valence = _EXPECTED_VALENCE.get(element)
        if max_valence is not None and count > max_valence:
            labels.append(label)
    return labels


def _missing_hydrogen_hint(crystal: CrystalStructure) -> bool:
    elements = {str(site.element) for site in crystal.sites_asym}
    if "H" in elements or "D" in elements:
        return False
    meta = crystal.metadata or {}
    formula_counts = _parse_formula_counts(meta.get("formula_sum") or meta.get("formula_moiety") or "")
    if formula_counts.get("H", 0.0) > 0.0:
        return True
    # Organic structures with no H are worth a low-severity hint when formula is absent.
    return bool(elements & {"C", "N", "O", "S", "P"}) and not bool(elements & _METALS)


def build_cif_diagnostics(crystal: CrystalStructure) -> CifDiagnosticsReport:
    diagnostics: list[CifDiagnostic] = []
    disorder = summarize_disorder(_site_records(crystal))
    occupancy = _occupancy_summary(crystal)
    special = _special_position_summary(crystal)
    symmetry = _symmetry_summary(crystal)
    adp = summarize_adps(crystal.sites_asym)
    short_contacts = _short_contact_records(crystal)
    metal_records = _metal_coordination_records(crystal)
    unusual_valence = _unusual_valence_labels(crystal)
    polymeric = _polymeric_network_hint(crystal)

    if _missing_hydrogen_hint(crystal):
        diagnostics.append(CifDiagnostic("warning", "cif.missing_h", "Formula or composition suggests hydrogen atoms, but no H/D atom sites are present.", "Atom sites", raw_tag="_atom_site_label"))
    if unusual_valence:
        diagnostics.append(CifDiagnostic("warning", "cif.unusual_valence", f"Unusual valence/bond count candidates: {', '.join(unusual_valence[:12])}.", "Geometry", label=", ".join(unusual_valence[:3]), raw_tag="_geom_bond"))
    if disorder.get("disordered_sites", 0):
        diagnostics.append(CifDiagnostic("info", "cif.disorder.summary", f"Disorder groups are present on {disorder.get('disordered_sites', 0)} atom sites.", "Disorder", raw_tag="_atom_site_disorder_group"))
    if occupancy.get("partial_occupancy_sites", 0) or occupancy.get("zero_or_negative_sites", 0) or occupancy.get("overfull_sites", 0):
        diagnostics.append(CifDiagnostic("info", "cif.occupancy.summary", f"Occupancy summary: partial={occupancy.get('partial_occupancy_sites', 0)}, invalid={occupancy.get('zero_or_negative_sites', 0) + occupancy.get('overfull_sites', 0)}.", "Occupancy", raw_tag="_atom_site_occupancy"))
    if special.get("candidate_count", 0):
        diagnostics.append(CifDiagnostic("info", "cif.special_position.summary", f"Special-position candidates: {special.get('candidate_count', 0)} atom sites.", "Symmetry", label=", ".join(special.get("candidate_labels", [])[:3]), raw_tag="_atom_site_fract_x"))
    diagnostics.append(CifDiagnostic("info", "cif.symmetry.summary", f"Space group {symmetry.get('space_group_name') or '—'} No. {symmetry.get('space_group_number') or '—'} with {symmetry.get('operation_count', 0)} symmetry operations.", "Symmetry", raw_tag="_space_group_symop_operation_xyz"))
    if short_contacts:
        first = short_contacts[0]
        diagnostics.append(CifDiagnostic("warning", "cif.short_contact", f"Short contact candidates: {len(short_contacts)}. First: {first.get('label1')}-{first.get('label2')} {first.get('distance'):.3f} Å.", "Geometry", label=f"{first.get('label1')}-{first.get('label2')}", raw_tag="_geom_bond_distance"))
    if polymeric:
        diagnostics.append(CifDiagnostic("info", "cif.polymeric_network", "CIF appears to describe a polymeric/infinite network or symmetry-expanded bonding.", "Connectivity", raw_tag="_geom_bond_site_symmetry_2"))
    if metal_records:
        diagnostics.append(CifDiagnostic("info", "cif.metal_coordination", f"Metal coordination candidates: {len(metal_records)} bonds/contacts involving metal centers.", "Connectivity", label=metal_records[0].get("label1", ""), raw_tag="_geom_bond"))
    if adp.get("invalid_tensors", 0):
        diagnostics.append(CifDiagnostic("warning", "cif.adp.invalid", f"Non-positive or invalid ADP tensors: {adp.get('invalid_tensors', 0)}.", "ADP", raw_tag="_atom_site_aniso_U_11"))

    # Merge reader warnings into the diagnostics panel without dropping legacy data.
    for item in getattr(crystal, "read_warnings", []) or []:
        code = str(getattr(item, "code", "cif.reader_warning"))
        if code.startswith("cif."):
            diag_code = code
        else:
            diag_code = f"cif.reader.{code}"
        diagnostics.append(CifDiagnostic(str(getattr(item, "severity", "warning")), diag_code, str(getattr(item, "message", "")), "Reader"))

    report_without_jumps = CifDiagnosticsReport(
        name=crystal.name,
        diagnostics=tuple(diagnostics),
        disorder_summary=disorder,
        occupancy_summary=occupancy,
        special_position_summary=special,
        symmetry_summary=symmetry,
        adp_summary=adp,
        short_contact_count=len(short_contacts),
        metal_coordination_count=len(metal_records),
        polymeric_network=polymeric,
    )
    jumps = tuple(raw_cif_jump_targets(crystal.path, report_without_jumps.diagnostics)) if crystal.path else ()
    report = CifDiagnosticsReport(
        name=report_without_jumps.name,
        diagnostics=report_without_jumps.diagnostics,
        disorder_summary=report_without_jumps.disorder_summary,
        occupancy_summary=report_without_jumps.occupancy_summary,
        special_position_summary=report_without_jumps.special_position_summary,
        symmetry_summary=report_without_jumps.symmetry_summary,
        adp_summary=report_without_jumps.adp_summary,
        short_contact_count=report_without_jumps.short_contact_count,
        metal_coordination_count=report_without_jumps.metal_coordination_count,
        polymeric_network=report_without_jumps.polymeric_network,
        raw_jump_targets=jumps,
    )
    crystal.metadata["cif_diagnostics"] = [item.as_dict() for item in report.diagnostics]
    crystal.metadata["cif_diagnostics_report"] = report.as_dict()
    crystal.metadata["cif_diagnostics_pending"] = False
    return report


def cif_diagnostics_text(report: CifDiagnosticsReport | Mapping[str, Any]) -> str:
    if isinstance(report, Mapping):
        name = str(report.get("name", "CIF"))
        diagnostics = [CifDiagnostic(str(d.get("severity", "warning")), str(d.get("code", "")), str(d.get("message", "")), str(d.get("section", "CIF")), str(d.get("label", "")), str(d.get("raw_tag", ""))) for d in report.get("diagnostics", [])]
        data = dict(report)
    else:
        name = report.name
        diagnostics = list(report.diagnostics)
        data = report.as_dict()
    counts: dict[str, int] = {}
    for diag in diagnostics:
        counts[diag.severity] = counts.get(diag.severity, 0) + 1
    lines = [f"CIF diagnostics: {name}", ""]
    if counts:
        lines.append("Severity summary: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    else:
        lines.append("No diagnostics.")
    lines.extend([
        f"Disorder: {data.get('disorder_summary', {})}",
        f"Occupancy: {data.get('occupancy_summary', {})}",
        f"Special positions: {data.get('special_position_summary', {})}",
        f"Symmetry: {data.get('symmetry_summary', {})}",
        f"ADP: {data.get('adp_summary', {})}",
        "",
        "Diagnostics:",
    ])
    if diagnostics:
        for idx, diag in enumerate(diagnostics, start=1):
            label = f" ({diag.label})" if diag.label else ""
            tag = f" [{diag.raw_tag}]" if diag.raw_tag else ""
            lines.append(f"{idx}. {diag.severity.upper()} {diag.code}{label}{tag}: {diag.message}")
    else:
        lines.append("- none")
    jumps = data.get("raw_jump_targets") or []
    if jumps:
        lines.extend(["", "Raw CIF jumps:"])
        for jump in jumps:
            if isinstance(jump, RawCifJumpTarget):
                lines.append(f"- line {jump.line_number}: {jump.code} ({jump.pattern})")
            elif isinstance(jump, Mapping):
                lines.append(f"- line {jump.get('line_number')}: {jump.get('code')} ({jump.get('pattern')})")
    return "\n".join(lines)


def _pattern_for_diagnostic(diag: CifDiagnostic) -> str:
    if diag.raw_tag:
        return str(diag.raw_tag)
    code_patterns = {
        "cif.missing_h": "_atom_site",
        "cif.disorder.summary": "_atom_site_disorder",
        "cif.occupancy.summary": "_atom_site_occupancy",
        "cif.special_position.summary": "_atom_site_fract",
        "cif.symmetry.summary": "_space_group_symop",
        "cif.short_contact": "_geom_bond",
        "cif.polymeric_network": "_geom_bond_site_symmetry",
        "cif.metal_coordination": "_geom_bond",
    }
    return code_patterns.get(diag.code, "data_")


def raw_cif_jump_targets(path: str, diagnostics: Sequence[CifDiagnostic | Mapping[str, Any]]) -> list[RawCifJumpTarget]:
    if not path:
        return []
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return []
    targets: list[RawCifJumpTarget] = []
    seen: set[tuple[str, int]] = set()
    for raw_diag in diagnostics:
        if isinstance(raw_diag, CifDiagnostic):
            diag = raw_diag
        else:
            diag = CifDiagnostic(str(raw_diag.get("severity", "warning")), str(raw_diag.get("code", "")), str(raw_diag.get("message", "")), str(raw_diag.get("section", "CIF")), str(raw_diag.get("label", "")), str(raw_diag.get("raw_tag", "")))
        pattern = _pattern_for_diagnostic(diag)
        if not pattern:
            continue
        line_no = 1
        for idx, line in enumerate(lines, start=1):
            if pattern.lower() in line.lower():
                line_no = idx
                break
        key = (diag.code, line_no)
        if key in seen:
            continue
        seen.add(key)
        targets.append(RawCifJumpTarget(diag.code, diag.label or diag.section, line_no, pattern, diag.section))
    return targets


def validate_crystal_structure(
    crystal: CrystalStructure,
    scalars: Mapping[str, Any] | None = None,
    loops: Sequence[tuple[list[str], list[list[str]]]] | None = None,
    *,
    loader: str = "gemmi",
) -> list[CifReadWarning]:
    scalars = scalars or {}
    warnings: list[CifReadWarning] = []
    if loader != "gemmi":
        warnings.append(CifReadWarning("fallback_parser", "gemmiでCIFを読めなかったため、互換パーサーで読み込みました。", "info"))
    if not crystal.sites_asym:
        warnings.append(CifReadWarning("atom_site_missing", "_atom_site loopに座標siteがありません。", "error"))
    if not _has_any(scalars, ("_cell_length_a", "_cell_length_b", "_cell_length_c")):
        warnings.append(CifReadWarning("cell_missing", "cell parameterが不足しているため、既定値が使われた可能性があります。", "error"))
    if len(crystal.symmetry_ops) <= 1 and (crystal.space_group_number not in (None, 1) or (crystal.space_group_name or "").strip().lower() not in {"", "p1", "p 1"}):
        warnings.append(CifReadWarning("symmetry_incomplete", "空間群情報に対して対称操作が少ない可能性があります。", "warning"))
    if not crystal.geom_bonds:
        warnings.append(CifReadWarning("geom_bond_missing", "_geom_bond がないため、表示用結合は共有結合半径から推定されます。", "info"))
    if not crystal.geom_hbonds:
        warnings.append(CifReadWarning("geom_hbond_missing", "_geom_hbond がないため、水素結合は座標から推定されます。", "info"))

    disorder = summarize_disorder(crystal.sites_asym)
    if disorder["partial_occupancy_sites"]:
        warnings.append(CifReadWarning("partial_occupancy", f"occupancy < 1 のsiteが {disorder['partial_occupancy_sites']} 個あります。Disorder/Occupancy表示制御を確認してください。", "info"))
    if disorder["disordered_sites"]:
        warnings.append(CifReadWarning("disorder_present", f"disorder group/assembly を持つsiteが {disorder['disordered_sites']} 個あります。", "info"))

    adp = summarize_adps(crystal.sites_asym)
    if adp["invalid_tensors"]:
        labels = ", ".join(list(adp["invalid_labels"])[:5])
        suffix = f" 例: {labels}" if labels else ""
        warnings.append(CifReadWarning("non_positive_adp", f"正定値でない可能性があるADP tensorが {adp['invalid_tensors']} 個あります。{suffix}", "warning"))

    for site in crystal.sites_asym:
        frac = np.asarray(site.frac, dtype=np.float64)
        if np.any(~np.isfinite(frac)):
            warnings.append(CifReadWarning("invalid_fractional_coordinate", f"{site.label} に有限でないfractional coordinateがあります。", "error"))
        elif np.any(frac < -0.05) or np.any(frac > 1.05):
            warnings.append(CifReadWarning("coordinate_outside_cell", f"{site.label} のfractional coordinateが標準単位胞外です。packing表示では折り返されます。", "info"))
            break
    return warnings
