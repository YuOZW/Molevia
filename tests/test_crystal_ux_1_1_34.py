from __future__ import annotations

from pathlib import Path

import numpy as np

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.custom_packing import apply_crystal_packing_to_molecule, build_packing_molecule
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import apply_crystal_view_to_molecule, build_display_molecule


def _identity() -> SymmetryOperation:
    return SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")


def _inversion() -> SymmetryOperation:
    return SymmetryOperation(2, -np.eye(3), np.zeros(3), "-x,-y,-z")


def _crystal() -> CrystalStructure:
    return CrystalStructure(
        name="symmetry_packing",
        path="",
        cell=UnitCell.from_parameters(10.0, 11.0, 12.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.1, 0.2, 0.3], dtype=float), disorder_group="1", disorder_assembly="A")],
        symmetry_ops=[_identity(), _inversion()],
        metadata={"disorder_summary": {"groups": {"2": 1}, "assemblies": {"B": 1}}},
    )


def test_packing_uses_space_group_symmetry_operations_directly() -> None:
    crystal = _crystal()

    mol = build_packing_molecule(crystal, 1, 1, 1)
    records = mol.metadata["crystal_instances"]
    fracs = sorted(tuple(round(float(v), 2) for v in rec["frac"]) for rec in records)
    symops = sorted(int(rec["symop_index"]) for rec in records)

    assert len(records) == 2
    assert symops == [0, 1]
    assert fracs == [(0.1, 0.2, 0.3), (0.9, 0.8, 0.7)]


def test_custom_packing_expands_each_requested_cell_with_symmetry_operations() -> None:
    crystal = _crystal()

    mol = build_packing_molecule(crystal, 2, 1, 1)
    records = mol.metadata["crystal_instances"]
    display_shifts = sorted(tuple(rec["display_cell_shift"]) for rec in records)

    assert len(records) == 4
    assert display_shifts == [(0, 0, 0), (0, 0, 0), (1, 0, 0), (1, 0, 0)]


def test_disorder_selection_metadata_survives_crystal_view_rebuilds() -> None:
    mol = build_display_molecule(_crystal(), "asymmetric")
    mol.metadata.update(
        {
            "crystal_min_occupancy_filter": 0.25,
            "crystal_disorder_group_filter": "1,2",
            "crystal_disorder_group_filters": ["1", "2"],
            "crystal_disorder_include_ungrouped": True,
            "crystal_disorder_assembly_filter": "A,B",
            "crystal_disorder_assembly_filters": ["A", "B"],
            "crystal_disorder_include_unassembled": True,
            "crystal_major_occupancy_only": True,
        }
    )

    apply_crystal_view_to_molecule(mol, "packing_1x1x1")

    assert mol.metadata["crystal_disorder_group_filters"] == ["1", "2"]
    assert mol.metadata["crystal_disorder_include_ungrouped"] is True
    assert mol.metadata["crystal_disorder_assembly_filters"] == ["A", "B"]
    assert mol.metadata["crystal_disorder_include_unassembled"] is True
    assert mol.metadata["crystal_major_occupancy_only"] is True


def test_disorder_selection_metadata_survives_custom_packing_rebuild() -> None:
    mol = build_display_molecule(_crystal(), "asymmetric")
    mol.metadata["crystal_disorder_group_filters"] = ["2"]
    mol.metadata["crystal_disorder_assembly_filters"] = ["B"]

    apply_crystal_packing_to_molecule(mol, 2, 1, 1)

    assert mol.metadata["crystal_disorder_group_filters"] == ["2"]
    assert mol.metadata["crystal_disorder_assembly_filters"] == ["B"]


def test_disorder_dialog_source_keeps_selected_values_even_if_not_in_candidates() -> None:
    source = Path("molecule_editor/gui/crystal/disorder_dialogs.py").read_text(encoding="utf-8")

    assert "_merge_disorder_candidates_with_selection" in source
    assert "list(candidates) + sorted" in source
