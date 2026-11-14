from __future__ import annotations

import numpy as np

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.environment_service import (
    CrystalEnvironmentRequest,
    build_environment_from_molecule,
    build_environment_result,
    grow_components_by_interactions,
    interaction_component_edges,
)
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule, build_interaction_grown_environment, build_selected_molecular_environment


def _identity() -> SymmetryOperation:
    return SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")


def _shifted_half_a() -> SymmetryOperation:
    return SymmetryOperation(2, np.eye(3), np.asarray([0.45, 0.0, 0.0], dtype=float), "x+0.45,y,z")


def _crystal() -> CrystalStructure:
    return CrystalStructure(
        name="env-service",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.10, 0.10, 0.10], dtype=float))],
        symmetry_ops=[_identity(), _shifted_half_a()],
    )


def test_environment_request_result_is_shared_by_selected_environment() -> None:
    crystal = _crystal()
    source = build_display_molecule(crystal, "packing_1x1x1")

    result = build_environment_from_molecule(source, [0], radius=5.0)
    mol = build_selected_molecular_environment(source, [0], radius=5.0)

    assert result.seed_records
    assert result.instances
    assert mol.metadata["crystal_display_mode"] == "selected_environment"
    assert mol.metadata["crystal_environment_radius"] == 5.0
    assert mol.metadata["crystal_environment_image_count"] >= 1
    assert len(mol.atoms) == len(result.instances)


def test_environment_service_can_be_called_from_anchored_seed_records() -> None:
    crystal = _crystal()
    seed = {
        "site_index": 0,
        "symop_index": 0,
        "cell_shift": (0, 0, 0),
        "cart": crystal.cell.frac_to_cartesian(np.asarray([0.10, 0.10, 0.10], dtype=float)),
    }

    result = build_environment_result(CrystalEnvironmentRequest(crystal=crystal, seed_records=[seed], radius=5.0))

    assert result.cell_ranges[0][0] <= 0 <= result.cell_ranges[0][1]
    assert result.metadata["crystal_environment_padding"] >= 1
    assert len(result.instances) >= 1


def test_contact_grow_uses_component_growth_service() -> None:
    mol = Molecule(
        "components",
        "",
        [Atom("C", 0, 0, 0), Atom("C", 1, 0, 0), Atom("O", 4, 0, 0), Atom("O", 5, 0, 0)],
        [Bond(0, 1, 1), Bond(2, 3, 1)],
    )
    comps = [0, 0, 1, 1]
    interactions = [{"type": "short_contact", "atoms": (1, 2), "distance": 3.0}]

    graph = interaction_component_edges(comps, interactions)
    grow = grow_components_by_interactions(comps, interactions, [0], generations=1)

    assert graph == {0: {1}, 1: {0}}
    assert grow.seed_components == (0,)
    assert grow.included_components == (0, 1)
    assert grow.selected_atom_indices == (0, 1, 2, 3)


def test_interaction_grown_environment_reuses_shared_seed_environment_path() -> None:
    crystal = CrystalStructure(
        name="grow",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[
            CrystalSite("C1", "C", np.asarray([0.10, 0.10, 0.10], dtype=float)),
            CrystalSite("O1", "O", np.asarray([0.70, 0.10, 0.10], dtype=float)),
        ],
        symmetry_ops=[_identity()],
    )
    source = build_display_molecule(crystal, "packing_1x1x1")

    grown = build_interaction_grown_environment(source, [0], radius=8.0, generations=1)

    assert grown.metadata["crystal_display_mode"] == "interaction_grow"
    assert grown.metadata["crystal_interaction_grow_radius"] == 8.0
    assert "crystal_environment_image_count" in grown.metadata
