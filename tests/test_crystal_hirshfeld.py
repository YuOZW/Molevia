from copy import deepcopy

import numpy as np
import pytest

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.parser_progress import ParserCancellationToken, ParserCancelledError
from molecule_editor.crystal.external_field import field_structure_identity
from molecule_editor.crystal.figure_state import display_instance_ids
from molecule_editor.crystal.hirshfeld import analyze_hirshfeld, validate_hirshfeld
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell


def hirshfeld_fixture(*, gamma=90, element="C"):
    cell = UnitCell.from_parameters(4, 5, 6, 90, 90, gamma)
    site = CrystalSite("A1", element, np.array([.5, .5, .5]))
    operation = SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")
    crystal = CrystalStructure("analytic", "", cell, [site], [operation],
                               metadata={"cif_source_sha256": "a" * 64, "data_block": "analytic"})
    xyz = cell.frac_to_cartesian(site.frac)
    molecule = Molecule("analytic", "", [Atom(element, *xyz)], metadata={
        "crystal_structure": crystal,
        "crystal_instances": [{"site_index": 0, "symop_index": 0, "cell_shift": [0, 0, 0]}],
    })
    ids = display_instance_ids(molecule)
    point = xyz + [2, 0, 0]
    points = [point + [0, -.2, -.2], point + [0, .2, -.2], point + [0, .2, .2], point + [0, -.2, .2]]
    manifest = {
        "definition": "promolecule/procrystal", "isovalue": .5,
        "density_model": "analytic testing declaration", "density_source": "unit-test fixture",
        "software": "test fixture", "software_version": "1", "resolution": .4,
        "environment": {"cutoff_angstrom": 8},
        "policies": {"hydrogen": "as_cif", "occupancy": "full_only", "disorder": "ordered_only"},
        "target_instances": ids, "vdw_radii": {"source": "Bondi carbon test value", "values": {"C": 1.7}},
        "bin_edges": {"di": [0, 2, 2.5, 5], "de": [0, 2, 2.5, 5]},
    }
    layer = {"surface": {"points": np.asarray(points).tolist(), "triangles": [[0, 1, 2], [0, 2, 3]], "scalars": []},
             "source_details": {"declared_metadata": {"hirshfeld": manifest}},
             "declared_target": field_structure_identity(molecule), "declared_cell": cell.frac_to_cart.tolist(),
             "coordinate_system": "cartesian", "issues": []}
    return layer, molecule


def test_centroid_distances_and_fingerprint_conserve_exact_triangle_area():
    layer, molecule = hirshfeld_fixture()
    original = deepcopy(layer)
    result = analyze_hirshfeld(layer, molecule, [0])
    analysis = result["hirshfeld"]
    assert analysis["status"] == "verified"
    assert layer == original and result["surface"] == layer["surface"]
    properties = analysis["triangle_properties"]
    expected = np.sqrt(4 + 2 * (.2 / 3) ** 2)
    assert properties["di"] == pytest.approx([expected, expected])
    assert properties["de"] == pytest.approx([expected, expected])
    assert properties["d_norm"] == pytest.approx([2 * (expected - 1.7) / 1.7] * 2)
    assert properties["bin_indices"] == [[1, 1], [1, 1]]
    fingerprint = analysis["fingerprint"]
    assert fingerprint["total_area"] == pytest.approx(.16)
    assert np.asarray(fingerprint["area"]).sum() == pytest.approx(.16)
    assert fingerprint["pairs"] == [{"inside": "C", "outside": "C", "area": pytest.approx(.16), "percent": 100.0}]
    assert fingerprint["unclassified_area"] == 0


def test_oblique_multi_cell_nearest_image_matches_independent_enumeration():
    layer, molecule = hirshfeld_fixture(gamma=17)
    # The short perpendicular separation of nearly parallel a and b vectors
    # requires searching lattice shifts beyond the nearest unit cells.
    crystal = molecule.metadata["crystal_structure"]
    center = np.asarray(molecule.atoms[0].pos())
    analysis = analyze_hirshfeld(layer, molecule, [0])["hirshfeld"]
    points = np.asarray(layer["surface"]["points"])
    shifts = np.array([(a, b, c) for a in range(-9, 10) for b in range(-9, 10) for c in range(-3, 4)
                       if (a, b, c) != (0, 0, 0)])
    candidates = center + shifts @ crystal.cell.frac_to_cart
    expected = np.linalg.norm(points[:, None, :] - candidates[None, :, :], axis=2).min(axis=1)
    assert analysis["point_properties"]["de"] == pytest.approx(expected)
    assert all(identifier != display_instance_ids(molecule)[0] for identifier in analysis["point_properties"]["outside_ids"])


def test_missing_radius_and_outside_bins_keep_denominator_explicit():
    layer, molecule = hirshfeld_fixture(element="Xe")
    analysis = analyze_hirshfeld(layer, molecule, [0])["hirshfeld"]
    assert analysis["fingerprint"]["unclassified_area"] == 0
    assert analysis["fingerprint"]["d_norm_unavailable_area"] == pytest.approx(.16)
    assert np.asarray(analysis["fingerprint"]["area"]).sum() == pytest.approx(.16)
    assert analysis["fingerprint"]["pairs"][0]["inside"] == "Xe"
    assert analysis["fingerprint"]["pairs"][0]["percent"] == 100
    assert analysis["point_properties"]["d_norm"] == [None] * 4
    layer, molecule = hirshfeld_fixture()
    layer["source_details"]["declared_metadata"]["hirshfeld"]["bin_edges"] = {"di": [0, 1], "de": [0, 1]}
    analysis = analyze_hirshfeld(layer, molecule, [0])["hirshfeld"]
    assert analysis["fingerprint"]["outside_bins_area"] == pytest.approx(.16)
    assert analysis["fingerprint"]["pairs"][0]["percent"] == 100


def test_unverified_surface_retains_generic_geometry_and_declares_reason():
    layer, molecule = hirshfeld_fixture()
    del layer["source_details"]["declared_metadata"]["hirshfeld"]["density_model"]
    result = analyze_hirshfeld(layer, molecule, [0])
    assert result["hirshfeld"]["status"] == "unverified"
    assert any("density_model" in reason for reason in result["hirshfeld"]["diagnostics"])
    assert result["surface"] == layer["surface"]
    layer, molecule = hirshfeld_fixture()
    layer["declared_target"]["source_sha256"] = "b" * 64
    assert analyze_hirshfeld(layer, molecule, [0])["hirshfeld"]["status"] == "unverified"
    layer, molecule = hirshfeld_fixture()
    layer["declared_target"]["structure_sha256"] = "b" * 64
    assert analyze_hirshfeld(layer, molecule, [0])["hirshfeld"]["status"] == "unverified"


def test_policy_conflict_and_missing_geometry_leave_generic_diagnostics():
    layer, molecule = hirshfeld_fixture()
    molecule.metadata["crystal_structure"].sites_asym[0].occupancy = .5
    layer["declared_target"] = field_structure_identity(molecule)
    result = analyze_hirshfeld(layer, molecule, [0])
    assert result["hirshfeld"]["status"] == "unverified"
    assert "policies" in result["hirshfeld"]["diagnostics"][0]
    layer, molecule = hirshfeld_fixture()
    layer["surface"]["points"] = []
    result = analyze_hirshfeld(layer, molecule, [0])
    assert result["hirshfeld"]["status"] == "unverified"
    assert "surface" in result["hirshfeld"]["diagnostics"][0]


def test_restored_verified_analysis_rechecks_declaration_and_target_identity():
    layer, molecule = hirshfeld_fixture()
    analysis = analyze_hirshfeld(layer, molecule, [0])["hirshfeld"]
    corrupted = deepcopy(analysis)
    del corrupted["manifest"]["density_source"]
    with pytest.raises(ValueError, match="density_source"):
        validate_hirshfeld(corrupted, layer["surface"])
    corrupted = deepcopy(analysis)
    corrupted["registration"]["declared_target"]["structure_sha256"] = "b" * 64
    with pytest.raises(ValueError, match="target identity"):
        validate_hirshfeld(corrupted, layer["surface"])
    corrupted = deepcopy(analysis)
    corrupted["point_properties"]["inside_ids"][0] = corrupted["point_properties"]["outside_ids"][0]
    with pytest.raises(ValueError, match="interior nucleus"):
        validate_hirshfeld(corrupted, layer["surface"])


def test_validation_rejects_corrupt_area_and_cancellation_is_observed():
    layer, molecule = hirshfeld_fixture()
    analysis = analyze_hirshfeld(layer, molecule, [0])["hirshfeld"]
    analysis["fingerprint"]["area"][1][1] += 1
    with pytest.raises(ValueError, match="conserve"):
        validate_hirshfeld(analysis, layer["surface"])
    token = ParserCancellationToken()
    token.cancel()
    with pytest.raises(ParserCancelledError):
        analyze_hirshfeld(layer, molecule, [0], DocumentLoadOptions(parser_cancel_token=token))


def test_final_bin_edge_and_repeated_nearest_ties_are_deterministic():
    layer, molecule = hirshfeld_fixture()
    center = np.asarray(molecule.atoms[0].pos()) + [2, 0, 0]
    layer["surface"] = {"points": [list(center + delta) for delta in ((0, -.2, -.2), (0, .2, -.2), (0, 0, .4))],
                        "triangles": [[0, 1, 2]], "scalars": []}
    layer["source_details"]["declared_metadata"]["hirshfeld"]["bin_edges"] = {"di": [0, 1, 2], "de": [0, 1, 2]}
    result = analyze_hirshfeld(layer, molecule, [0])["hirshfeld"]
    assert result["triangle_properties"]["di"] == pytest.approx([2])
    assert result["triangle_properties"]["de"] == pytest.approx([2])
    assert result["triangle_properties"]["bin_indices"] == [[1, 1]]
    assert result["fingerprint"]["outside_bins_area"] == 0
    repeated = analyze_hirshfeld(layer, molecule, [0])["hirshfeld"]
    assert result == repeated
