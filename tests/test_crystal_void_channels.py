from copy import deepcopy
from itertools import product

import numpy as np
import pytest

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.parser_progress import ParserCancellationToken, ParserCancelledError
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.periodic_connectivity import periodic_graph_components
from molecule_editor.crystal.void_channels import (
    build_void_channels, decode_void_labels, label_periodic_voids, probe_free_grid,
    validate_void_channels, void_component_mesh,
)


def _molecule(*, gamma=90, frac=(.5, .5, .5), radius=1.0):
    cell = UnitCell.from_parameters(6, 6, 6, 90, 90, gamma)
    site = CrystalSite("C1", "C", np.array(frac))
    operation = SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")
    crystal = CrystalStructure("probe test", "", cell, [site], [operation],
                               metadata={"cif_source_sha256": "a" * 64, "data_block": "probe"})
    position = cell.frac_to_cartesian(site.frac)
    molecule = Molecule("probe", "", [Atom("C", *position)], metadata={"crystal_structure": crystal})
    settings = {"probe_radius": 0, "vdw_radii": {"source": "analytic sphere radius", "values": {"C": radius}},
                "grid_resolution": 16}
    return molecule, settings


@pytest.mark.parametrize("dimension", [0, 1, 2, 3])
def test_periodic_void_winding_dimension(dimension):
    mask = np.zeros((8, 8, 8), dtype=bool)
    if dimension == 0:
        # Connected across the displayed seam, but it does not wind around the cell.
        mask[[0, 7], 3, 3] = True
    elif dimension == 1:
        mask[:, 3, 3] = True
    elif dimension == 2:
        mask[:, :, 3] = True
    else:
        mask[:] = True
    labels, components = label_periodic_voids(mask)
    assert len(components) == 1
    assert components[0]["dimension"] == dimension
    assert components[0]["voxel_count"] == int(mask.sum())
    assert np.count_nonzero(labels) == int(mask.sum())


def test_periodic_graph_diagonal_winding_and_finite_boundary_edge():
    components = periodic_graph_components(3, [(0, 1, [1, 0, 0]), (1, 2, [0, 0, 0])])
    assert components[0]["dimension"] == 0
    components = periodic_graph_components(2, [(0, 1, [1, 0, 0]), (0, 1, [0, -1, 0])])
    assert components[0]["dimension"] == 1
    assert components[0]["directions"] == [[1, 1, 0]]


def test_oblique_periodic_probe_matches_independent_image_enumeration():
    molecule, settings = _molecule(gamma=14, frac=(.1, .9, .4), radius=1.4)
    settings["grid_resolution"] = 12
    actual, sites, _ = probe_free_grid(molecule, settings)
    assert sites == [0]
    crystal = molecule.metadata["crystal_structure"]
    points = (np.indices(actual.shape).reshape(3, -1).T + .5) / 12 @ crystal.cell.frac_to_cart
    shifts = np.array(list(product(range(-4, 5), repeat=3)))
    atoms = (crystal.sites_asym[0].frac + shifts) @ crystal.cell.frac_to_cart
    distances = np.linalg.norm(points[:, None, :] - atoms[None, :, :], axis=2)
    expected = (distances.min(axis=1) > 1.4).reshape(actual.shape)
    np.testing.assert_array_equal(actual, expected)


def test_resolution_volume_approaches_known_sphere_and_labels_preserve_totals():
    molecule, settings = _molecule(radius=1.5)
    reference_void_fraction = 1 - 4 * np.pi * 1.5**3 / 3 / 216
    records = []
    for resolution in (16, 32):
        record = build_void_channels(molecule, {**settings, "grid_resolution": resolution})
        records.append(record)
        assert record["void_fraction"] == pytest.approx(reference_void_fraction, abs=.006)
        assert sum(component["volume"] for component in record["components"]) == pytest.approx(record["void_volume"])
        assert record["components"][0]["dimension"] == 3
    assert abs(records[1]["void_fraction"] - reference_void_fraction) < abs(records[0]["void_fraction"] - reference_void_fraction)
    record = records[0]
    record["mesh"] = void_component_mesh(record)
    record["mesh_component"] = None
    assert record["mesh"]["triangles"]
    assert validate_void_channels(record, molecule) == record
    broken = deepcopy(record)
    broken["grid"]["sha256"] = "b" * 64
    with pytest.raises(ValueError, match="hash"):
        decode_void_labels(broken)


def test_visibility_does_not_change_void_atom_adoption_and_explicit_exclusions_do():
    molecule, settings = _molecule()
    molecule.metadata["crystal_figure_state"] = {"hidden_ids": ["any"]}
    complete = build_void_channels(molecule, settings)
    excluded = build_void_channels(molecule, {**settings, "excluded_site_indices": [0]})
    assert complete["adopted_sites"] == [0]
    assert excluded["adopted_sites"] == [] and excluded["void_fraction"] == 1
    assert excluded["components"][0]["dimension"] == 3


def test_void_cancellation_and_disorder_policy():
    molecule, settings = _molecule()
    token = ParserCancellationToken()
    token.cancel()
    with pytest.raises(ParserCancelledError):
        build_void_channels(molecule, settings, options=DocumentLoadOptions(parser_cancel_token=token))
    sites = molecule.metadata["crystal_structure"].sites_asym
    sites[0].disorder_assembly, sites[0].disorder_group = "A", "1"
    sites.append(CrystalSite("C2", "C", np.array([.6, .5, .5]), disorder_assembly="A", disorder_group="2"))
    with pytest.raises(ValueError, match="mutually exclusive"):
        build_void_channels(molecule, {**settings, "disorder": "explicit", "included_site_indices": [0, 1]})
    adopted = build_void_channels(molecule, {**settings, "disorder": "explicit", "included_site_indices": [0]})
    assert adopted["adopted_sites"] == [0]
