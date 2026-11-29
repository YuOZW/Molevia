from __future__ import annotations

from copy import deepcopy
import json

import numpy as np
import pytest

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.structure_comparison import (
    comparison_atom_ids,
    discover_atom_mapping,
    fit_crystal_structures,
    resolve_fit_pairs,
    transform_mobile_structure,
    validate_comparison_fit,
)


def _structure(points, *, symbols=None, labels=None):
    symbols = symbols or ["C"] * len(points)
    molecule = Molecule("fixture", "", [Atom(symbol, *point) for symbol, point in zip(symbols, points)])
    if labels:
        molecule.metadata["crystal_instances"] = [
            {"site_index": i, "symop_index": 0, "cell_shift": (0, 0, 0), "label": label}
            for i, label in enumerate(labels)
        ]
    return molecule


def test_partial_fit_and_separate_evaluation_survive_json_roundtrip():
    reference = _structure([[0, 0, 0], [2, 0, 0], [0, 2, 0], [0, 0, 2]])
    rotation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
    mobile_points = np.asarray([atom.pos() for atom in reference.atoms], dtype=float) @ rotation + [5, -3, 2]
    mobile_points[3, 2] += 0.5
    mobile = _structure(mobile_points)
    result = fit_crystal_structures(reference, mobile, [[2, 2], [0, 0], [1, 1]], evaluation_pairs=[[3, 3]])
    assert result["fit_rmsd"] == pytest.approx(0, abs=1e-12)
    assert result["evaluation_rmsd"] == pytest.approx(0.5)
    assert result["fit_pairs"][0]["reference_index"] == 2
    saved = json.loads(json.dumps(result))
    validate_comparison_fit(saved, reference=reference, mobile=mobile)
    assert resolve_fit_pairs(reference, mobile, saved["fit_pairs"]) == [(2, 2), (0, 0), (1, 1)]
    assert np.linalg.det(saved["rotation"]) == pytest.approx(1)


def test_reflected_tetrahedron_cannot_have_zero_fit_rmsd():
    points = np.array([[0, 0, 0], [2, 0, 0], [0, 3, 0], [0, 0, 4]])
    reference = _structure(points)
    mobile = _structure(points * [-1, 1, 1])
    result = fit_crystal_structures(reference, mobile, [[i, i] for i in range(4)])
    assert np.linalg.det(result["rotation"]) == pytest.approx(1)
    assert result["fit_rmsd"] > 0.5
    malformed = deepcopy(result)
    malformed["rotation"] = np.diag([-1, 1, 1]).tolist()
    with pytest.raises(ValueError, match="反射"):
        validate_comparison_fit(malformed)


def test_weighted_fit_minimizes_weighted_error_and_preserves_sources():
    reference = _structure([[0, 0, 0], [2, 0, 0], [0, 2, 0], [1, 1, 3]])
    mobile = _structure([[0, 0, 0], [2, 0, 0], [0, 2, 0], [1, 1, 4]])
    pairs = [[i, i] for i in range(4)]
    weights = np.array([10, 10, 10, 1])
    uniform = fit_crystal_structures(reference, mobile, pairs)
    weighted = fit_crystal_structures(reference, mobile, pairs, fit_weights=weights, evaluation_weights=weights)
    ref_points = np.array([a.pos() for a in reference.atoms])
    mob_points = np.array([a.pos() for a in mobile.atoms])
    uniform_error = np.average(np.sum((mob_points @ uniform["rotation"] + uniform["translation"] - ref_points) ** 2, axis=1), weights=weights)
    assert weighted["fit_rmsd"] ** 2 < uniform_error
    before = [a.pos() for a in mobile.atoms]
    derived = transform_mobile_structure(mobile, weighted)
    assert derived.read_only and derived is not mobile
    assert [a.pos() for a in mobile.atoms] == before
    assert derived.atoms[0] is not mobile.atoms[0]


def test_label_matches_are_explicit_and_symmetric_graph_mapping_stays_ambiguous():
    reference = _structure([[0, 0, 0], [1, 0, 0], [0, 1, 0]], labels=["C1", "C2", "N1"], symbols=["C", "C", "N"])
    mobile = _structure([[1, 0, 0], [0, 0, 0], [0, 1, 0]], labels=["C2", "C1", "N1"], symbols=["C", "C", "N"])
    mapping = discover_atom_mapping(reference, mobile)
    assert mapping["status"] == "resolved"
    assert mapping["method"] == "unique_cif_labels"
    assert mapping["pairs"] == [[0, 1], [1, 0], [2, 2]]
    symmetric = _structure([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
    symmetric.bonds = [Bond(0, 1), Bond(1, 2), Bond(2, 3), Bond(3, 0)]
    mapping = discover_atom_mapping(symmetric, deepcopy(symmetric))
    assert mapping["status"] == "ambiguous"
    assert mapping["pairs"] == []
    assert len(mapping["candidates"]) == 8
    bounded = discover_atom_mapping(symmetric, deepcopy(symmetric), max_candidates=2)
    assert bounded["status"] == "ambiguous" and bounded["truncated"]
    assert len(bounded["candidates"]) == 2


@pytest.mark.parametrize("pairs,weights", [([[0, 0], [1, 1], [1, 2]], None), ([[0, 0], [1, 1], [9, 2]], None), ([[0, 0], [1, 1], [2, 2]], [1, 0, 1])])
def test_invalid_mapping_or_weight_is_rejected(pairs, weights):
    molecule = _structure([[0, 0, 0], [1, 0, 0], [0, 1, 0]])
    with pytest.raises(ValueError):
        fit_crystal_structures(molecule, molecule, pairs, fit_weights=weights)


def test_collinear_points_and_changed_source_are_rejected():
    collinear = _structure([[0, 0, 0], [1, 0, 0], [2, 0, 0]])
    with pytest.raises(ValueError, match="共線"):
        fit_crystal_structures(collinear, collinear, [[i, i] for i in range(3)])
    molecule = _structure([[0, 0, 0], [1, 0, 0], [0, 1, 0]])
    result = fit_crystal_structures(molecule, molecule, [[i, i] for i in range(3)])
    result["fit_pairs"][0]["mobile_id"] = "missing"
    with pytest.raises(ValueError, match="解決"):
        validate_comparison_fit(result, reference=molecule, mobile=molecule)
    result = fit_crystal_structures(molecule, molecule, [[i, i] for i in range(3)])
    molecule.atoms[0].x += 1
    with pytest.raises(ValueError, match="変更"):
        transform_mobile_structure(molecule, result)


def test_transformed_symmetry_adp_uses_cartesian_rotation():
    from molecule_editor.crystal.adp import cif_u_to_cartesian, transform_cartesian_adp
    from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell

    cell = UnitCell.from_parameters(5, 6, 7, 75, 81, 104)
    tensor = np.diag([0.01, 0.03, 0.06])
    symmetry = np.diag([-1, -1, 1])
    crystal = CrystalStructure("adp", "", cell, [CrystalSite("C1", "C", np.array([0.2, 0.3, 0.4]))],
                               [SymmetryOperation(0, symmetry, np.zeros(3), "-x,-y,z")])
    mobile = _structure([[0, 0, 0], [2, 0, 0], [0, 2, 0]], labels=["C1", "C2", "C3"])
    mobile.metadata["crystal_structure"] = crystal
    mobile.metadata["crystal_unit_cell"] = cell.as_metadata()
    for record in mobile.metadata["crystal_instances"]:
        record["uij"] = tensor.tolist()
    rotation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
    reference = _structure(np.array([a.pos() for a in mobile.atoms]) @ rotation)
    result = fit_crystal_structures(reference, mobile, [[i, i] for i in range(3)])
    transformed = transform_mobile_structure(mobile, result)
    expected = rotation.T @ transform_cartesian_adp(cif_u_to_cartesian(tensor, cell.frac_to_cart), cell.frac_to_cart, symmetry) @ rotation
    np.testing.assert_allclose(transformed.metadata["crystal_instances"][0]["uij"], expected, atol=1e-12)
    assert transformed.metadata["crystal_instances"][0]["uij_basis"] == "cartesian"
    assert comparison_atom_ids(transformed) == comparison_atom_ids(mobile)
    np.testing.assert_array_equal(mobile.metadata["crystal_instances"][0]["uij"], tensor)
