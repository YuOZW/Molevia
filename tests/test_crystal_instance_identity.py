from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import _expanded_neighborhood_instances, build_display_molecule, expand_crystal
from molecule_editor.crystal.raw_symmetry import expand_raw_asu_symmetry_ranges
from molecule_editor.crystal.symmetry_images import flatten_images, generate_asu_images


def _crystal(sites: list[CrystalSite]) -> CrystalStructure:
    return CrystalStructure(
        "identity", "", UnitCell.from_parameters(10, 10, 10, 90, 90, 90), sites,
        [
            SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z"),
            SymmetryOperation(2, -np.eye(3), np.zeros(3), "-x,-y,-z"),
        ],
    )


@pytest.mark.parametrize("mode", ["raw", "unit_cell", "neighborhood"])
def test_coincident_disorder_sites_retain_source_identity(mode: str) -> None:
    crystal = _crystal([
        CrystalSite("C1A", "C", np.zeros(3), occupancy=0.5, disorder_assembly="A", disorder_group="1"),
        CrystalSite("C1B", "C", np.zeros(3), occupancy=0.5, disorder_assembly="A", disorder_group="2"),
    ])
    if mode == "raw":
        instances, _, _ = expand_raw_asu_symmetry_ranges(crystal, ((0, 1), (0, 1), (0, 1)))
    elif mode == "unit_cell":
        instances, _ = expand_crystal(crystal, "unit_cell")
    else:
        instances, _ = _expanded_neighborhood_instances(crystal, padding=1)
        instances = [inst for inst in instances if np.allclose(inst.frac, 0)]
    assert [inst.site_index for inst in instances] == [0, 1]
    assert [inst.disorder_group for inst in instances] == ["1", "2"]


@pytest.mark.parametrize("disable_native", [False, True])
def test_asu_images_deduplicate_each_special_site_and_keep_distinct_sites(monkeypatch, disable_native: bool) -> None:
    if disable_native:
        monkeypatch.setenv("MOLEVIA_DISABLE_NATIVE", "1")
    crystal = _crystal([
        CrystalSite("C1A", "C", np.zeros(3), disorder_assembly="A", disorder_group="1"),
        CrystalSite("C1B", "C", np.zeros(3), disorder_assembly="A", disorder_group="2"),
        CrystalSite("O1", "O", np.asarray([0.3, 0.2, 0.1])),
    ])
    instances, _ = flatten_images(generate_asu_images(crystal, ((0, 1), (0, 1), (0, 1))))
    assert [inst.site_index for inst in instances].count(0) == 1
    assert [inst.site_index for inst in instances].count(1) == 1
    assert [inst.site_index for inst in instances].count(2) == 2


@pytest.mark.parametrize("disable_native", [False, True])
def test_unwrapped_instances_reconstruct_from_symmetry_and_cell_shift(monkeypatch, disable_native: bool) -> None:
    if disable_native:
        monkeypatch.setenv("MOLEVIA_DISABLE_NATIVE", "1")
    crystal = _crystal([
        CrystalSite("C1", "C", np.asarray([0.95, 0.5, 0.5])),
        CrystalSite("C2", "C", np.asarray([0.05, 0.5, 0.5])),
    ])
    images = generate_asu_images(crystal, ((0, 1), (0, 1), (0, 1)))
    for image in images:
        positions = np.asarray([inst.cart for inst in image.instances])
        assert np.linalg.norm(positions[1] - positions[0]) == pytest.approx(1.0)
        for inst in image.instances:
            expected = crystal.symmetry_ops[inst.symop_index].apply(crystal.sites_asym[inst.site_index].frac) + inst.cell_shift
            np.testing.assert_allclose(inst.frac, expected, atol=1e-12)


@pytest.mark.parametrize("disable_native", [False, True])
def test_symmetry_exchanging_distinct_sites_preserves_each_identity(monkeypatch, disable_native: bool) -> None:
    if disable_native:
        monkeypatch.setenv("MOLEVIA_DISABLE_NATIVE", "1")
    crystal = _crystal([
        CrystalSite("C1A", "C", np.asarray([0.1, 0.2, 0.3]), disorder_assembly="A", disorder_group="1"),
        CrystalSite("C1B", "C", np.asarray([0.9, 0.8, 0.7]), disorder_assembly="A", disorder_group="2"),
    ])
    instances, _ = flatten_images(generate_asu_images(crystal, ((0, 1), (0, 1), (0, 1))))
    assert len(instances) == 4
    assert {inst.symop_index for inst in instances if inst.site_index == 0} == {0, 1}
    assert {inst.symop_index for inst in instances if inst.site_index == 1} == {0, 1}


def test_wrapped_unit_cell_instances_reconstruct_from_symmetry_and_cell_shift() -> None:
    crystal = _crystal([CrystalSite("O1", "O", np.asarray([0.2, 0.3, 0.4]))])
    instances, _ = expand_crystal(crystal, "packing_2x2x2")
    for inst in instances:
        expected = crystal.symmetry_ops[inst.symop_index].apply(crystal.sites_asym[inst.site_index].frac) + inst.cell_shift
        np.testing.assert_allclose(inst.frac, expected, atol=1e-12)


def test_symmetry_half_molecule_completion_preserves_bond_length() -> None:
    crystal = _crystal([CrystalSite("C1", "C", np.asarray([0.075, 0.5, 0.5]))])
    completed = build_display_molecule(crystal, "complete_asymmetric_molecules")
    assert len(completed.atoms) == 2
    assert len(completed.bonds) == 1
    positions = np.asarray([[atom.x, atom.y, atom.z] for atom in completed.atoms])
    assert np.linalg.norm(positions[1] - positions[0]) == pytest.approx(1.5)


@pytest.mark.parametrize("mode, molecule_count", [("packing_1x1x1", 1), ("packing_2x2x2", 8)])
def test_packing_completes_symmetry_half_molecules(mode: str, molecule_count: int) -> None:
    crystal = _crystal([CrystalSite("C1", "C", np.asarray([0.075, 0.5, 0.5]))])
    packed = build_display_molecule(crystal, mode)
    assert len(packed.atoms) == 2 * molecule_count
    assert len(packed.bonds) == molecule_count
    positions = np.asarray([[atom.x, atom.y, atom.z] for atom in packed.atoms])
    for bond in packed.bonds:
        assert np.linalg.norm(positions[bond.j] - positions[bond.i]) == pytest.approx(1.5)
    for record in packed.metadata["crystal_instances"]:
        expected = crystal.symmetry_ops[record["symop_index"]].apply(crystal.sites_asym[record["site_index"]].frac) + record["cell_shift"]
        np.testing.assert_allclose(record["frac"], expected, atol=1e-12)


def test_cross_symmetry_infinite_network_keeps_bounded_preview_warning() -> None:
    crystal = _crystal([CrystalSite("C1", "C", np.asarray([0.25, 0.5, 0.5]))])
    crystal.cell = UnitCell.from_parameters(3, 10, 10, 90, 90, 90)
    packed = build_display_molecule(crystal, "packing_1x1x1")
    assert len(packed.atoms) == 2
    assert "packing_completion_warning" in crystal.metadata
