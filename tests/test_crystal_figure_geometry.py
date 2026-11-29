from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.figure_geometry import (
    automatic_ring_groups, build_geometry_annotation, build_plane_comparison,
    compare_planes, evaluate_geometry_annotation, least_squares_plane, projected_twist,
)
from molecule_editor.crystal.analysis import default_contact_criteria, detect_halogen_bonds, detect_pi_pi


def _molecule(points):
    return Molecule("geometry", "", [Atom("C", *point) for point in points], metadata={
        "crystal_instances": [{"site_index": index, "symop_index": index % 2, "cell_shift": (0, 0, 0), "label": f"C{index}"}
                              for index in range(len(points))],
    })


def test_plane_pair_reports_defined_quantities_for_parallel_and_tilted_planes():
    base = np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]])
    first = least_squares_plane(base)
    second = least_squares_plane(base + [1.2, 0, 3.4])
    result = compare_planes(first, second)
    assert result["normal_component"] == pytest.approx(3.4)
    assert result["parallel_spacing"] == pytest.approx(3.4)
    assert result["in_plane_slip"] == pytest.approx(1.2)
    assert first["rms_deviation"] == pytest.approx(0)
    theta = np.deg2rad(60)
    tilted = base @ np.array([[1, 0, 0], [0, np.cos(theta), np.sin(theta)], [0, -np.sin(theta), np.cos(theta)]])
    comparison = compare_planes(first, least_squares_plane(tilted + [0, 0, 3]))
    assert comparison["plane_angle"] == pytest.approx(60)
    assert comparison["parallel_spacing"] is None
    assert comparison["first_to_second_plane"] == pytest.approx(1.5)
    assert comparison["second_to_first_plane"] == pytest.approx(3)


@pytest.mark.parametrize("points", [[], [[0, 0, float("nan")]]])
def test_invalid_geometry_is_rejected(points):
    with pytest.raises(ValueError):
        least_squares_plane(points)


def test_degenerate_planes_and_projected_axes_are_undefined():
    assert least_squares_plane([[0, 0, 0], [1, 0, 0], [2, 0, 0]])["normal"] is None
    assert least_squares_plane([[0, 0, 0], [1, 0, 0]])["normal"] is None
    assert projected_twist([0, 0, 1], [1, 0, 0], [0, 0, 1]) is None
    assert projected_twist([1, 0, 0], [0, 1, 0], [0, 0, 1]) == pytest.approx(90)
    assert projected_twist([0, 1, 0], [1, 0, 0], [0, 0, 1]) == pytest.approx(-90)


def test_geometry_annotations_recalculate_from_stable_images_and_preserve_definition():
    mol = _molecule([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 3], [1, 0, 3], [0, 1, 3]])
    first = build_geometry_annotation(mol, [0, 1, 2], name="ring A")
    second = build_geometry_annotation(mol, [3, 4, 5], name="ring B")
    pair = build_plane_comparison(mol, first, second)
    assert pair["values"]["parallel_spacing"] == pytest.approx(3)
    assert pair["groups"][0]["selection_source"] == "manual"
    for atom in mol.atoms[3:]:
        atom.z = 4
    refreshed = evaluate_geometry_annotation(mol, pair)
    assert refreshed["values"]["parallel_spacing"] == pytest.approx(4)
    assert refreshed["definition"] == pair["definition"]
    mol.metadata["crystal_instances"][3]["cell_shift"] = (1, 0, 0)
    unresolved = evaluate_geometry_annotation(mol, pair)
    assert unresolved["status"] == "unresolved" and unresolved["values"] == {}


def _two_rings():
    angles = np.arange(6) * np.pi / 3
    ring = np.column_stack([np.cos(angles) * 1.4, np.sin(angles) * 1.4, np.zeros(6)])
    mol = _molecule(np.concatenate([ring, ring + [1, 0, 3.5]]))
    mol.bonds = [Bond(offset + i, offset + (i + 1) % 6) for offset in (0, 6) for i in range(6)]
    return mol


def test_ring_selection_and_pi_candidates_preserve_recognition_and_thresholds():
    mol = _two_rings()
    groups = automatic_ring_groups(mol)
    assert len(groups) == 2
    assert all(group["aromaticity"] == "unassigned" for group in groups)
    [candidate] = detect_pi_pi(mol)
    assert candidate["source"] == "geometry_candidate"
    assert candidate["normal_component"] == pytest.approx(3.5)
    assert candidate["slippage"] == pytest.approx(1)
    assert candidate["criteria"]["max_slip"] == 2.2
    assert detect_pi_pi(mol, criteria={"pi_pi": {"max_slip": .5}}) == []
    assert default_contact_criteria({"pi_pi": {"max_slip": .5}})["pi_pi"]["max_plane_angle"] == 30


def test_halogen_candidates_record_chemistry_and_accept_custom_limits():
    mol = Molecule("halogen", "", [Atom("C", 0, 0, 0), Atom("I", 1.8, 0, 0), Atom("O", 5, 0, 0)], [Bond(0, 1)])
    [candidate] = detect_halogen_bonds(mol, criteria={"halogen_bond": {"min_angle": 170}})
    assert candidate["source"] == "geometry_candidate"
    assert candidate["angle"] == pytest.approx(180)
    assert candidate["criteria"]["min_angle"] == 170
    assert "locally_exclusive_disorder" in candidate["criteria"]["excluded"]
    assert detect_halogen_bonds(mol, criteria={"halogen_bond": {"vdw_tolerance": -.5}}) == []
