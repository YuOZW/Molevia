from __future__ import annotations

import numpy as np

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.analysis import detect_hydrogen_bonds, detect_short_contacts
from molecule_editor.crystal.cif_reader import read_cif_crystal
from molecule_editor.crystal.packing import build_display_molecule


def _reported_molecule(tmp_path, *, hydrogen="H1", symmetry="7_655"):
    path = tmp_path / "reported.cif"
    path.write_text(f"""data_reported
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_space_group_name_H-M_alt 'P -1'
loop_
_space_group_symop_id
_space_group_symop_operation_xyz
7 '-x,-y,-z'
4 'x,y,z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
N1 N 0.1 0 0
H1 H 0.2 0 0
O1 O 0.6 0 0
loop_
_geom_hbond_atom_site_label_D
_geom_hbond_atom_site_label_H
_geom_hbond_atom_site_label_A
_geom_hbond_distance_DH
_geom_hbond_distance_HA
_geom_hbond_distance_DA
_geom_hbond_angle_DHA
_geom_hbond_site_symmetry_A
N1 {hydrogen} O1 1.00(2) 2.10(3) 3.10(3) 179(2) {symmetry}
""", encoding="utf-8")
    crystal = read_cif_crystal(str(path))
    return build_display_molecule(crystal, "asu_symmetry_packing_2x2x2")


def test_reported_contacts_follow_declared_symmetry_and_preserve_reported_values(tmp_path):
    mol = _reported_molecule(tmp_path)
    reported = detect_hydrogen_bonds(mol, include_candidates=False)
    assert reported
    assert len({item["contact_id"] for item in reported}) == len(reported)
    contact = next(item for item in reported if np.allclose(mol.atoms[item["atoms"][0]].pos(), [1, 0, 0]))
    assert contact["source"] == "cif_reported"
    assert contact["symmetry_code"] == "7_655"
    assert contact["reported_values"]["distance_ha"] == 2.1
    assert contact["raw_tags"]["_geom_hbond_distance_HA"] == "2.10(3)"
    assert np.isclose(contact["recalculated_values"]["distance_ha"], 2.0)
    assert np.isclose(contact["angle"], 180.0)
    # Reported contacts survive geometric cutoffs chosen by the user.
    assert len(detect_hydrogen_bonds(mol, max_ha=0.1, max_da=0.2)) == len(reported)


def test_missing_reported_hydrogen_leaves_angle_undefined(tmp_path):
    mol = _reported_molecule(tmp_path, hydrogen="H_unknown")
    contacts = detect_hydrogen_bonds(mol, include_candidates=False)
    assert contacts
    assert all(item["angle"] is None for item in contacts)
    assert all(item["status"] == "hydrogen_coordinates_unavailable" for item in contacts)
    assert all(item["recalculated_values"]["distance_ha"] is None for item in contacts)


def test_unresolved_symmetry_is_retained_without_connecting_another_image(tmp_path):
    mol = _reported_molecule(tmp_path, symmetry="42_555")
    assert detect_hydrogen_bonds(mol, include_candidates=False) == []
    [unresolved] = mol.metadata["crystal_unresolved_reported_contacts"]
    assert unresolved["status"] == "unresolved_symmetry"
    assert unresolved["symmetry_code"] == "42_555"


def test_reported_contact_resolves_special_position_alias(tmp_path):
    mol = _reported_molecule(tmp_path)
    path = tmp_path / "reported.cif"
    path.write_text(path.read_text(encoding="utf-8").replace("O1 O 0.6 0 0", "O1 O 0.5 0 0"), encoding="utf-8")
    mol = build_display_molecule(read_cif_crystal(str(path)), "asu_symmetry_packing_2x2x2")
    contacts = detect_hydrogen_bonds(mol, include_candidates=False)
    contact = next(item for item in contacts if np.allclose(mol.atoms[item["atoms"][0]].pos(), [1, 0, 0]))
    assert np.isclose(contact["distance"], 3.0)
    acceptor_record = mol.metadata["crystal_instances"][contact["atoms"][-1]]
    assert acceptor_record["symop_index"] == 0


def test_candidate_provenance_and_profile_are_explicit():
    mol = Molecule("candidate", "", [Atom("N", 0, 0, 0), Atom("H", 1, 0, 0), Atom("O", 3, 0, 0)], [Bond(0, 1)])
    [contact] = detect_hydrogen_bonds(mol)
    assert contact["source"] == "geometry_candidate"
    assert contact["status"] == "candidate"
    assert contact["criteria"]["max_ha"] == 2.75
    assert contact["donor_acceptor_distance"] == 3.0
    assert detect_hydrogen_bonds(mol, max_ha=1.9) == []


def test_no_hydrogens_produces_proximity_with_undefined_angle():
    mol = Molecule("no-h", "", [Atom("N", 0, 0, 0), Atom("O", 3, 0, 0)])
    [contact] = detect_hydrogen_bonds(mol)
    assert contact["classification"] == "donor_acceptor_proximity"
    assert contact["angle"] is None
    assert contact["recalculated_values"]["distance_ha"] is None
    from molecule_editor.crystal.interaction_explorer import build_crystal_contact_table_rows

    [row] = build_crystal_contact_table_rows(mol, [contact])
    assert row.display_type == "D···A proximity candidate"
    assert row.source == "geometry_candidate"


def test_crystal_short_contacts_default_to_intermolecular_with_explicit_override():
    mol = Molecule("chain", "", [Atom("C", 0, 0, 0), Atom("C", 0, 2, 0), Atom("C", 2, 2, 0), Atom("C", 2, 0, 0)], [Bond(0, 1), Bond(1, 2), Bond(2, 3)])
    assert any(item["atoms"] == (0, 3) for item in detect_short_contacts(mol))
    mol.metadata["crystal_view"] = True
    assert detect_short_contacts(mol) == []
    [contact] = detect_short_contacts(mol, intermolecular_only=False)
    assert contact["atoms"] == (0, 3)
    assert contact["intermolecular"] is False
    assert contact["source"] == "geometry_candidate"


def test_short_contacts_only_exclude_disorder_groups_in_the_same_local_image():
    mol = Molecule("disorder", "", [Atom("O", 0, 0, 0), Atom("O", 2, 0, 0)], metadata={
        "crystal_view": True,
        "crystal_instances": [
            {"disorder_assembly": "A", "disorder_group": "1", "symop_index": 0, "cell_shift": [0, 0, 0]},
            {"disorder_assembly": "A", "disorder_group": "2", "symop_index": 0, "cell_shift": [0, 0, 0]},
        ],
    })
    assert detect_short_contacts(mol) == []
    mol.metadata["crystal_instances"][1]["cell_shift"] = [1, 0, 0]
    assert len(detect_short_contacts(mol)) == 1
