from __future__ import annotations

import numpy as np

from molecule_editor.crystal.display_service import (
    CrystalDisplayRequest,
    CrystalDisplayResult,
    build_crystal_display,
    normalized_crystal_display_mode,
)
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule, expand_crystal


def _identity() -> SymmetryOperation:
    return SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")


def _shifted_half_a() -> SymmetryOperation:
    return SymmetryOperation(2, np.eye(3), np.asarray([0.5, 0.0, 0.0], dtype=float), "x+1/2,y,z")


def _crystal() -> CrystalStructure:
    return CrystalStructure(
        name="display-service",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.10, 0.20, 0.30], dtype=float))],
        symmetry_ops=[_identity(), _shifted_half_a()],
    )


def test_display_request_result_wraps_asymmetric_expansion() -> None:
    crystal = _crystal()
    result = build_crystal_display(CrystalDisplayRequest(crystal=crystal, mode="asymmetric"))

    assert isinstance(result, CrystalDisplayResult)
    assert result.mode == "asymmetric"
    assert result.label
    assert result.cell_ranges == ((0, 1), (0, 1), (0, 1))
    assert len(result.instances) == 1
    assert result.instances[0].label == "C1"


def test_build_display_molecule_uses_display_service_metadata() -> None:
    crystal = _crystal()
    mol = build_display_molecule(crystal, "packing_1x1x1", color_by_molecule=True)

    assert mol.metadata["crystal_display_mode"] == "packing_1x1x1"
    assert mol.metadata["crystal_display_label"]
    assert mol.metadata["crystal_color_by_molecule"] is True
    assert len(mol.metadata["crystal_instances"]) == 2


def test_expand_crystal_preserves_legacy_two_value_api() -> None:
    crystal = _crystal()
    instances, ranges = expand_crystal(crystal, "asymmetric")

    assert len(instances) == 1
    assert ranges == ((0, 1), (0, 1), (0, 1))


def test_display_mode_normalization_keeps_legacy_default() -> None:
    assert normalized_crystal_display_mode("unknown-mode") == "unit_cell"
