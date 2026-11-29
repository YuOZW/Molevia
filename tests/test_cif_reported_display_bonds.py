from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.crystal.display_connectivity import infer_display_bonds
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalBondRecord, CrystalSite, CrystalStructure, UnitCell
from molecule_editor.crystal.spacegroup_symmetry import resolve_space_group_symmetry


def _crystal_and_instances():
    ops, metadata = resolve_space_group_symmetry(None, None, ["-x,-y,-z", "x+1,y,z"], cif_ids=["7", "4"])
    crystal = CrystalStructure(
        "reported", "", UnitCell.from_parameters(10, 10, 10, 90, 90, 90),
        [CrystalSite("C1", "C", np.array([0.10, 0.2, 0.3])), CrystalSite("C2", "C", np.array([-0.32, -0.2, -0.3]))],
        ops, metadata=metadata,
        geom_bonds=[CrystalBondRecord("C1", "C2", 2.2, ".", "7_555")],
    )

    def instance(site_index, symop_index, shift):
        site = crystal.sites_asym[site_index]
        frac = crystal.symmetry_ops[symop_index].apply(site.frac) + shift
        return CrystalAtomInstance(site_index, symop_index, tuple(shift), frac, crystal.cell.frac_to_cartesian(frac), site.element, site.label)

    # Include the common inversion of the pair, and a nearby wrong cell image.
    instances = [instance(0, 0, (0, 0, 0)), instance(1, 1, (0, 0, 0)), instance(0, 1, (2, 0, 0)), instance(1, 0, (2, 0, 0)), instance(1, 1, (1, 0, 0))]
    return crystal, instances


def test_reported_bond_uses_declared_id_and_common_symmetry_transform():
    crystal, instances = _crystal_and_instances()
    bonds = infer_display_bonds(instances, crystal, allow_scipy_fallback=False)
    assert {(bond.i, bond.j) for bond in bonds} == {(0, 1), (2, 3)}
    assert crystal.metadata.get("unresolved_geom_bonds", []) == []


def test_reported_bond_resolves_cell_translation_in_operation_representative():
    crystal, instances = _crystal_and_instances()
    crystal.geom_bonds[0].site_symmetry_1 = "4_455"  # x+1 combined with -1 is the source image.
    crystal.geom_bonds[0].site_symmetry_2 = "7_555"
    bonds = infer_display_bonds(instances, crystal, allow_scipy_fallback=False)
    assert {(bond.i, bond.j) for bond in bonds} == {(0, 1), (2, 3)}


@pytest.mark.parametrize("reference", ["1_555", "?", "invalid"])
def test_unresolved_reference_does_not_attach_a_nearest_display_image(reference):
    crystal, instances = _crystal_and_instances()
    crystal.geom_bonds[0].site_symmetry_2 = reference
    bonds = infer_display_bonds(instances, crystal, allow_scipy_fallback=False)
    assert bonds == []
    assert crystal.metadata["unresolved_geom_bonds"][0]["symmetry_2"] == reference


def test_missing_target_image_does_not_make_a_hanging_or_nearest_bond():
    crystal, instances = _crystal_and_instances()
    # C1 is present, but the only C2 pose is displaced by a whole cell.
    bonds = infer_display_bonds([instances[0], instances[4]], crystal, allow_scipy_fallback=False)
    assert bonds == []
