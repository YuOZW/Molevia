from copy import deepcopy
import json

import numpy as np
import pytest

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.parser_progress import ParserCancellationToken, ParserCancelledError
from molecule_editor.crystal.coordination import build_coordination, validate_coordination
from molecule_editor.crystal.figure_state import display_instance_ids
from molecule_editor.crystal.models import CrystalBondRecord, CrystalSite, CrystalStructure, SymmetryOperation, UnitCell


def _molecule(points, *, reports=(), cell_size=10):
    cell = UnitCell.from_parameters(cell_size, cell_size, cell_size, 90, 90, 90)
    sites = [CrystalSite(f"A{index}", "Cu" if index == 0 else "N", np.asarray(point, dtype=float))
             for index, point in enumerate(points)]
    operation = SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")
    crystal = CrystalStructure("coordination", "", cell, sites, [operation], geom_bonds=list(reports),
                               metadata={"cif_source_sha256": "a" * 64, "data_block": "coordination"})
    return Molecule("coordination", "", [Atom(site.element, *cell.frac_to_cartesian(site.frac)) for site in sites],
                    metadata={"crystal_structure": crystal, "crystal_instances": [
                        {"site_index": index, "symop_index": 0, "cell_shift": [0, 0, 0]}
                        for index in range(len(sites))]})


def test_tetrahedron_manual_geometry_and_source_are_preserved():
    center = np.array([.5, .5, .5])
    offsets = np.array([[1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1]]) * .1
    molecule = _molecule([center, *(center + offsets)])
    original = [atom.pos() for atom in molecule.atoms]
    result = build_coordination(molecule, {"selected_indices": list(range(5)), "include_reported": False})
    row, = result["centers"]
    assert row["coordination_number"] == 4 and row["geometry"] == "polyhedron"
    assert len(row["mesh"]["triangles"]) == 4
    assert [ligand["distance"] for ligand in row["ligands"]] == pytest.approx([np.sqrt(3)] * 4)
    assert all(ligand["evidence"] == ["manual"] for ligand in row["ligands"])
    assert result["network"]["components"][0]["dimension"] == 0
    assert [atom.pos() for atom in molecule.atoms] == original
    assert validate_coordination(result, molecule) == result


def test_planar_and_degenerate_ligands_have_explicit_geometry():
    molecule = _molecule([[.5, .5, .5], [.4, .5, .5], [.5, .4, .5], [.6, .5, .5], [.5, .6, .5]])
    layer = build_coordination(molecule, {"selected_indices": [0, 1, 2, 3, 4]})
    assert layer["centers"][0]["geometry"] == "planar"
    assert len(layer["centers"][0]["mesh"]["triangles"]) == 2
    layer = build_coordination(molecule, {"selected_indices": [0, 1, 3]})
    assert layer["centers"][0]["geometry"] == "linear"
    assert layer["centers"][0]["mesh"]["triangles"] == []
    assert layer["issues"][0]["code"] == "coordination_degenerate"


def test_reported_periodic_chain_deduplicates_reverse_and_manual_evidence():
    molecule = _molecule([[0, 0, 0]], reports=[
        CrystalBondRecord("A0", "A0", site_symmetry_2="1_655"),
        CrystalBondRecord("A0", "A0", site_symmetry_2="1_455"),
    ])
    identifier = json.loads(display_instance_ids(molecule)[0])
    identifier[4] = [1, 0, 0]
    ligand = json.dumps(identifier, separators=(",", ":"))
    layer = build_coordination(molecule, {"center_ids": display_instance_ids(molecule), "ligand_ids": [ligand]})
    center, = layer["centers"]
    assert center["coordination_number"] == 2
    assert len(layer["network"]["edges"]) == 1
    assert layer["network"]["components"] == [{"nodes": [0], "dimension": 1, "directions": [[1, 0, 0]]}]
    combined = next(row for row in center["ligands"] if row["fractional"][0] == 1)
    assert set(combined["evidence"]) == {"cif_reported", "manual"}
    assert all(row["distance"] == pytest.approx(10) for row in center["ligands"])


def test_finite_seam_bond_and_2d_periodic_net_are_distinct():
    molecule = _molecule([[.95, .5, .5], [.05, .5, .5]], reports=[
        CrystalBondRecord("A0", "A1", site_symmetry_2="1_655")])
    layer = build_coordination(molecule, {"selected_indices": [0]})
    assert layer["network"]["components"][0]["dimension"] == 0
    assert layer["centers"][0]["ligands"][0]["distance"] == pytest.approx(1)
    crystal = molecule.metadata["crystal_structure"]
    crystal.geom_bonds.extend([CrystalBondRecord("A0", "A0", site_symmetry_2="1_655"),
                               CrystalBondRecord("A0", "A0", site_symmetry_2="1_565")])
    layer = build_coordination(molecule, {"selected_indices": [0]})
    assert layer["network"]["components"][0]["dimension"] == 2
    assert layer["network"]["components"][0]["directions"] == [[0, 1, 0], [1, 0, 0]]


def test_candidate_cutoff_and_exclusion_preserve_explicit_reason():
    molecule = _molecule([[.5, .5, .5], [.6, .5, .5], [.5, .6, .5], [.5, .5, .8]])
    ids = display_instance_ids(molecule)
    layer = build_coordination(molecule, {"center_ids": [ids[0]], "geometric_cutoff": 1.1,
                                           "excluded_ligand_ids": [ids[1]], "ligand_elements": ["N"]})
    ligands = layer["centers"][0]["ligands"]
    assert len(ligands) == 1 and ligands[0]["id"] == ids[2]
    assert ligands[0]["evidence"] == ["geometric"]
    assert ligands[0]["reports"] == [{"source": "geometric", "cutoff_angstrom": 1.1}]
    tampered = deepcopy(layer)
    tampered["network"]["components"][0]["dimension"] = 3
    with pytest.raises(ValueError, match="periodicity"):
        validate_coordination(tampered)


def test_linker_bonds_complete_periodic_component_away_from_center():
    molecule = _molecule([[.1, .5, .5], [.3, .5, .5], [.6, .5, .5], [.9, .5, .5]], reports=[
        CrystalBondRecord("A0", "A1"), CrystalBondRecord("A1", "A2"), CrystalBondRecord("A2", "A3"),
        CrystalBondRecord("A3", "A0", site_symmetry_2="1_655"),
    ])
    layer = build_coordination(molecule, {"selected_indices": [0]})
    assert layer["centers"][0]["coordination_number"] == 2
    assert len(layer["network"]["nodes"]) == 4
    assert len(layer["network"]["edges"]) == 4
    assert layer["network"]["components"][0]["dimension"] == 1
    ligand = next(row for row in layer["centers"][0]["ligands"] if row["site_index"] == 1)
    excluded = build_coordination(molecule, {"selected_indices": [0], "excluded_ligand_ids": [ligand["id"]]})
    assert excluded["centers"][0]["coordination_number"] == 1
    assert excluded["network"]["components"][0]["dimension"] == 0


def test_special_position_ids_are_deduplicated_and_cancellation_checked():
    molecule = _molecule([[0, 0, 0], [.2, 0, 0]])
    crystal = molecule.metadata["crystal_structure"]
    crystal.symmetry_ops.append(SymmetryOperation(2, -np.eye(3), np.zeros(3), "-x,-y,-z"))
    center, ligand = display_instance_ids(molecule)
    equivalent_center = json.loads(center)
    equivalent_center[3] = 1
    layer = build_coordination(molecule, {"center_ids": [center, json.dumps(equivalent_center)],
                                           "ligand_ids": [ligand, ligand]})
    assert len(layer["centers"]) == 1
    assert layer["centers"][0]["coordination_number"] == 2
    assert len(layer["network"]["edges"]) == 2
    token = ParserCancellationToken()
    token.cancel()
    with pytest.raises(ParserCancelledError):
        build_coordination(molecule, {"center_ids": [center]},
                           options=DocumentLoadOptions(parser_cancel_token=token))


def test_geometric_candidates_respect_mutually_exclusive_disorder():
    molecule = _molecule([[.5, .5, .5], [.6, .5, .5]])
    crystal = molecule.metadata["crystal_structure"]
    for index, site in enumerate(crystal.sites_asym):
        site.disorder_assembly = "A"
        site.disorder_group = str(index + 1)
    layer = build_coordination(molecule, {"selected_indices": [0], "geometric_cutoff": 2})
    assert layer["centers"][0]["coordination_number"] == 0


@pytest.mark.parametrize("source", ["manual", "cif_reported"])
def test_manual_and_reported_disorder_edges_are_diagnosed(source):
    molecule = _molecule([[.3, .5, .5], [.4, .5, .5], [.5, .5, .5]],
                         reports=[CrystalBondRecord("A0", "A1"), CrystalBondRecord("A1", "A2")])
    crystal = molecule.metadata["crystal_structure"]
    crystal.sites_asym[0].disorder_assembly = "A"
    crystal.sites_asym[0].disorder_group = "1"
    crystal.sites_asym[1].disorder_assembly = "A"
    crystal.sites_asym[1].disorder_group = "2"
    indices = [0, 1] if source == "manual" else [0]
    layer = build_coordination(molecule, {"selected_indices": indices, "include_reported": source == "cif_reported"})
    assert layer["centers"][0]["coordination_number"] == 0
    assert layer["network"]["edges"] == []
    issue = next(row for row in layer["issues"] if row["code"] == "coordination_disorder_incompatible")
    assert issue["evidence"]["source"] == source
    first, second = json.loads(issue["first_id"]), json.loads(issue["second_id"])
    assert first[4] == second[4] == [0, 0, 0]
    # Distinct local cell images have independently chosen conformations.
    second[4] = [1, 0, 0]
    ids = display_instance_ids(molecule)
    translated = build_coordination(molecule, {"center_ids": [ids[0]], "ligand_ids": [json.dumps(second)],
                                               "include_reported": False})
    assert translated["centers"][0]["coordination_number"] == 1


def test_incompatible_linker_reports_do_not_create_a_periodic_net():
    molecule = _molecule([[.1, .5, .5], [.3, .5, .5], [.6, .5, .5]], reports=[
        CrystalBondRecord("A0", "A1"), CrystalBondRecord("A1", "A2"),
        CrystalBondRecord("A2", "A0", site_symmetry_2="1_655"),
    ])
    crystal = molecule.metadata["crystal_structure"]
    crystal.sites_asym[1].disorder_assembly = crystal.sites_asym[2].disorder_assembly = "A"
    crystal.sites_asym[1].disorder_group = "1"
    crystal.sites_asym[2].disorder_group = "2"
    layer = build_coordination(molecule, {"selected_indices": [0]})
    assert layer["centers"][0]["coordination_number"] == 2
    assert layer["network"]["components"][0]["dimension"] == 0
    assert any(row["code"] == "coordination_disorder_incompatible" for row in layer["issues"])


def test_periodic_network_is_anchored_to_the_selected_packing_image():
    molecule = _molecule([[.2, .5, .5]], reports=[CrystalBondRecord("A0", "A0", site_symmetry_2="1_655")])
    center = display_instance_ids(molecule)[0]
    shifted = json.loads(center)
    shifted[4] = [2, 0, 0]
    base = build_coordination(molecule, {"center_ids": [center]})
    translated = build_coordination(molecule, {"center_ids": [json.dumps(shifted)]})
    assert translated["network"]["anchor"] == [2, 0, 0]
    assert translated["network"]["components"] == base["network"]["components"]
    np.testing.assert_allclose(np.asarray(translated["network"]["display_edges"]),
                               np.asarray(base["network"]["display_edges"]) + [20, 0, 0])
    assert validate_coordination(translated, molecule) == translated
