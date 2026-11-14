from __future__ import annotations

import numpy as np

from molecule_editor.core.models import Bond, Molecule
from molecule_editor.crystal.cif_validation import validate_crystal_structure
from molecule_editor.crystal.display_ranges import (
    component_index_map,
    ranges_for_cell_shift,
    seed_display_ranges,
    source_display_ranges,
    subset_bonds,
)
from molecule_editor.crystal.models import (
    CrystalAtomInstance,
    CrystalSite,
    CrystalStructure,
    SymmetryOperation,
    UnitCell,
)
from molecule_editor.crystal.seed_anchor import anchor_seed_records, normalized_shift, seed_indices_from_records


def _identity_op() -> SymmetryOperation:
    return SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")


def _crystal(*, site_frac=(0.2, 0.3, 0.4), space_group_name: str | None = "P 1") -> CrystalStructure:
    return CrystalStructure(
        name="test",
        path="test.cif",
        cell=UnitCell.from_parameters(10, 11, 12, 90, 90, 90),
        sites_asym=[CrystalSite("C1", "C", np.asarray(site_frac, dtype=np.float64))],
        symmetry_ops=[_identity_op()],
        space_group_name=space_group_name,
        space_group_number=1,
    )


def test_normalized_shift_accepts_sequence_like_values_and_falls_back() -> None:
    assert normalized_shift([1.2, "-2", 3, 99]) == (1, -2, 3)
    assert normalized_shift((0, 0)) == (0, 0, 0)
    assert normalized_shift(None) == (0, 0, 0)


def test_anchor_seed_records_recovers_cell_shift_from_fractional_or_cartesian_target() -> None:
    crystal = _crystal(site_frac=(0.2, 0.3, 0.4))
    cart = crystal.cell.frac_to_cartesian(np.asarray([1.2, -0.7, 2.4]))

    records = anchor_seed_records(
        crystal,
        [
            {"site_index": 0, "symop_index": 0, "frac": [1.2, -0.7, 2.4], "cell_shift": [9, 9, 9]},
            {"site_index": 0, "symop_index": 0, "cart": cart.tolist()},
            {"site_index": 99, "symop_index": 0, "cell_shift": [4, 5, 6]},
        ],
    )

    assert records[0]["display_cell_shift"] == (9, 9, 9)
    assert records[0]["anchor_cell_shift"] == (1, -1, 2)
    assert records[1]["anchor_cell_shift"] == (1, -1, 2)
    assert records[2]["anchor_cell_shift"] == (4, 5, 6)


def test_seed_indices_from_records_prefers_precise_cart_match_then_cell_shift() -> None:
    instances = [
        CrystalAtomInstance(0, 0, (1, -1, 2), np.asarray([1.2, -0.7, 2.4]), np.asarray([1.0, 2.0, 3.0]), "C", "C1"),
        CrystalAtomInstance(0, 0, (1, -1, 2), np.asarray([1.2, -0.7, 2.4]), np.asarray([9.0, 9.0, 9.0]), "C", "C1"),
        CrystalAtomInstance(0, 0, (0, 0, 0), np.asarray([0.2, 0.3, 0.4]), np.asarray([4.0, 4.0, 4.0]), "C", "C1"),
    ]

    indices = seed_indices_from_records(
        instances,
        [
            {"site_index": 0, "symop_index": 0, "anchor_cell_shift": [1, -1, 2], "cart": [9.0, 9.0, 9.0]},
            {"site_index": 0, "symop_index": 0, "anchor_cell_shift": [1, -1, 2]},
            {"site_index": 0, "symop_index": 0, "anchor_cell_shift": [0, 0, 0]},
        ],
    )

    assert indices == [1, 0, 2]


def test_display_ranges_and_bond_subset_helpers() -> None:
    assert ranges_for_cell_shift((-1, 0, 2)) == ((-1, 0), (0, 1), (2, 3))
    assert seed_display_ranges([]) == ((0, 1), (0, 1), (0, 1))
    assert seed_display_ranges([{"display_cell_shift": [2, 3, 4]}]) == ((2, 3), (3, 4), (4, 5))

    source = Molecule("crystal", "", atoms=[], metadata={"crystal_cell_ranges": ((-1, 2), (0, 1), (3, 5))})
    assert source_display_ranges(source, []) == ((-1, 2), (0, 1), (3, 5))
    source.metadata["crystal_display_mode"] = "unit_cell"
    assert source_display_ranges(source, [{"cell_shift": [7, 8, 9]}]) == ((7, 8), (8, 9), (9, 10))

    assert subset_bonds([Bond(4, 2, 2), Bond(2, 8, 1), Bond(0, 4, 3)], [2, 4]) == [Bond(1, 0, 2)]
    assert component_index_map([3, 3, 4, 3]) == {3: [0, 1, 3], 4: [2]}


def test_cif_validation_reports_missing_sections_disorder_adp_and_coordinate_warnings() -> None:
    crystal = _crystal(site_frac=(-0.2, 0.5, 0.5), space_group_name="P 21/c")
    crystal.space_group_number = 14
    crystal.sites_asym[0].occupancy = 0.5
    crystal.sites_asym[0].disorder_group = "1"
    crystal.sites_asym[0].uij = np.diag([0.01, -0.01, 0.02])

    warnings = validate_crystal_structure(crystal, scalars={}, loader="fallback")
    codes = {warning.code for warning in warnings}

    assert {
        "fallback_parser",
        "cell_missing",
        "symmetry_incomplete",
        "geom_bond_missing",
        "geom_hbond_missing",
        "partial_occupancy",
        "disorder_present",
        "non_positive_adp",
        "coordinate_outside_cell",
    }.issubset(codes)
