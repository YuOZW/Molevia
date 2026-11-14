from __future__ import annotations

from typing import Any, Dict

from molecule_editor.core.startup_trace import startup_span
from molecule_editor.crystal.models import CrystalStructure


def _compute_standardization(crystal: CrystalStructure):
    from molecule_editor.crystal.standardize import summarize_standardization

    return summarize_standardization(crystal)


def _compute_diagnostics(crystal: CrystalStructure):
    from molecule_editor.crystal.cif_validation import build_cif_diagnostics

    return build_cif_diagnostics(crystal)


def mark_crystal_analysis_pending(crystal: CrystalStructure) -> None:
    crystal.metadata.setdefault("standardization_pending", True)
    crystal.metadata.setdefault("cif_diagnostics_pending", True)


def ensure_crystal_standardization(crystal: CrystalStructure) -> Dict[str, Any]:
    cached = crystal.metadata.get("standardization")
    if isinstance(cached, dict) and not crystal.metadata.get("standardization_pending", False):
        return cached
    with startup_span(
        "cif.standardization",
        path=str(crystal.path),
        data_name=str(crystal.name),
        site_count=len(crystal.sites_asym),
        lazy=True,
    ):
        result = _compute_standardization(crystal).as_dict()
    crystal.metadata["standardization"] = result
    crystal.metadata["standardization_pending"] = False
    return result


def ensure_cif_diagnostics(crystal: CrystalStructure) -> Dict[str, Any]:
    cached = crystal.metadata.get("cif_diagnostics_report")
    if isinstance(cached, dict) and not crystal.metadata.get("cif_diagnostics_pending", False):
        return cached
    with startup_span(
        "cif.diagnostics",
        path=str(crystal.path),
        data_name=str(crystal.name),
        site_count=len(crystal.sites_asym),
        lazy=True,
    ):
        report = _compute_diagnostics(crystal)
        result = report.as_dict()
    crystal.metadata["cif_diagnostics"] = [item.as_dict() for item in report.diagnostics]
    crystal.metadata["cif_diagnostics_report"] = result
    crystal.metadata["cif_diagnostics_pending"] = False
    return result


def ensure_crystal_details(crystal: CrystalStructure) -> Dict[str, Dict[str, Any]]:
    return {
        "standardization": ensure_crystal_standardization(crystal),
        "diagnostics": ensure_cif_diagnostics(crystal),
    }


__all__ = [
    "ensure_cif_diagnostics",
    "ensure_crystal_details",
    "ensure_crystal_standardization",
    "mark_crystal_analysis_pending",
]
