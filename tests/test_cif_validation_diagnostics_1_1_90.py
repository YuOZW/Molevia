from __future__ import annotations

from pathlib import Path

import numpy as np

from molecule_editor.crystal.cif_reader import read_cif_crystal
from molecule_editor.crystal.cif_validation import (
    build_cif_diagnostics,
    cif_diagnostics_text,
    raw_cif_jump_targets,
)
from molecule_editor.crystal.models import CrystalBondRecord, CrystalSite, CrystalStructure, SymmetryOperation, UnitCell


def _identity() -> SymmetryOperation:
    return SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")


def test_1_1_90_disorder_occupancy_symmetry_missing_h_and_raw_jumps(tmp_path: Path) -> None:
    cif = tmp_path / "diagnostic_disorder.cif"
    cif.write_text(
        """
data_diag
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P -1'
_space_group_IT_number 2
_chemical_formula_sum 'C2 H6 O1'
loop_
_space_group_symop_operation_xyz
'x,y,z'
'-x,-y,-z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
_atom_site_disorder_assembly
_atom_site_disorder_group
C1A C 0.1 0.2 0.3 0.60 A 1
C1B C 0.2 0.2 0.3 0.40 A 2
O1 O 0.5 0.5 0.5 1.00 . .
""".strip(),
        encoding="utf-8",
    )

    crystal = read_cif_crystal(str(cif))
    report = build_cif_diagnostics(crystal)
    codes = {d.code for d in report.diagnostics}

    assert "cif.missing_h" in codes
    assert "cif.disorder.summary" in codes
    assert "cif.occupancy.summary" in codes
    assert "cif.symmetry.summary" in codes
    assert report.disorder_summary["disordered_sites"] == 2
    assert report.occupancy_summary["partial_occupancy_sites"] == 2
    assert report.symmetry_summary["operation_count"] == 2
    assert any(j.code == "cif.missing_h" for j in raw_cif_jump_targets(str(cif), report.diagnostics))
    assert "CIF diagnostics" in cif_diagnostics_text(report)
    assert "disorder" in cif_diagnostics_text(report).lower()

    assert any(item["code"] == "cif.missing_h" for item in crystal.metadata["cif_diagnostics"])
    assert "cif_diagnostics_report" in crystal.metadata


def test_1_1_90_short_contact_polymeric_metal_and_special_position_diagnostics() -> None:
    cell = UnitCell.from_parameters(5.0, 5.0, 5.0, 90.0, 90.0, 90.0)
    crystal = CrystalStructure(
        name="network",
        path="",
        cell=cell,
        sites_asym=[
            CrystalSite("Zn1", "Zn", np.asarray([0.0, 0.0, 0.0], dtype=float)),
            CrystalSite("O1", "O", np.asarray([0.02, 0.0, 0.0], dtype=float)),
            CrystalSite("C1", "C", np.asarray([0.5, 0.5, 0.5], dtype=float)),
        ],
        symmetry_ops=[_identity(), SymmetryOperation(2, -np.eye(3), np.zeros(3), "-x,-y,-z")],
        space_group_name="P -1",
        space_group_number=2,
        metadata={"formula_sum": "C1 O1 Zn1", "formula_moiety": "polymeric coordination network"},
        geom_bonds=[
            CrystalBondRecord("Zn1", "O1", 0.10, None, "2_555"),
            CrystalBondRecord("Zn1", "O1", 2.00, None, "2_555"),
            CrystalBondRecord("C1", "O1", 1.20, None, None),
        ],
    )

    report = build_cif_diagnostics(crystal)
    codes = {d.code for d in report.diagnostics}

    assert "cif.short_contact" in codes
    assert "cif.polymeric_network" in codes
    assert "cif.metal_coordination" in codes
    assert "cif.special_position.summary" in codes
    assert report.short_contact_count >= 1
    assert report.metal_coordination_count >= 1
    assert report.special_position_summary["candidate_count"] >= 1


def test_1_1_90_diagnostics_generation_does_not_require_gui() -> None:
    crystal = CrystalStructure(
        name="plain",
        path="",
        cell=UnitCell.from_parameters(4.0, 4.0, 4.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.1, 0.2, 0.3], dtype=float))],
        symmetry_ops=[_identity()],
    )

    report = build_cif_diagnostics(crystal)
    text = cif_diagnostics_text(report)

    assert report.name == "plain"
    assert isinstance(report.diagnostics, tuple)
    assert "CIF diagnostics" in text
