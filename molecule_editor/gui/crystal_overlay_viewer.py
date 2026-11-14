from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.packing_similarity import PackingSimilarityOptions, PackingSimilarityResult, compare_packing_similarity, packing_similarity_report, build_packing_overlay_molecule


@dataclass(frozen=True)
class CrystalOverlayPlan:
    reference_name: str
    mobile_name: str
    report: str
    overlay_molecule: Molecule | None
    result: PackingSimilarityResult


def build_crystal_overlay_plan(
    reference: Molecule,
    mobile: Molecule,
    *,
    options: PackingSimilarityOptions | None = None,
) -> CrystalOverlayPlan:
    result = compare_packing_similarity(reference, mobile, options=options)
    overlay = build_packing_overlay_molecule(reference, mobile, result)
    return CrystalOverlayPlan(reference.name, mobile.name, packing_similarity_report(result), overlay, result)
