from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.crystal.cif_reader import read_cif_block_refs, read_cif_crystal


def test_unknown_fractional_coordinates_use_valid_cartesian_or_skip_site(tmp_path):
    path = tmp_path / "missing.cif"
    path.write_text(
        """data_missing
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_Cartn_x
_atom_site_Cartn_y
_atom_site_Cartn_z
_atom_site_U_iso_or_equiv
C1 C 0.00(2) 0.3 0.4 . . . ?
O1 O ? 0.6 0.7 5 6 7 0
C2 C . 0.3 0.4 . . . .
C3 C nan 0.3 0.4 . . . .
""",
        encoding="utf-8",
    )

    [ref] = read_cif_block_refs(str(path))
    crystal = ref.build_crystal()
    first, second = crystal.sites_asym
    assert first.label == "C1"
    assert first.frac[0] == 0.0
    assert first.uiso is None
    assert first.raw_tags["_atom_site_fract_x"] == "0.00(2)"
    assert first.raw_tags["_atom_site_Cartn_x"] == "."
    assert first.raw_tags["_atom_site_U_iso_or_equiv"] == "?"
    assert second.label == "O1"
    assert second.uiso == 0.0
    np.testing.assert_allclose(second.frac, [0.5, 0.6, 0.7])
    assert [row["_atom_site_fract_x"] for row in crystal.metadata["unresolved_cif_sites"]] == [".", "nan"]
    assert any(warning.code == "unresolved_site_coordinates" for warning in crystal.read_warnings)


def test_triclinic_cartesian_roundtrip_matches_cell_metric(tmp_path):
    path = tmp_path / "triclinic.cif"
    path.write_text(
        """data_triclinic
_cell_length_a 6
_cell_length_b 7
_cell_length_c 8
_cell_angle_alpha 75
_cell_angle_beta 81
_cell_angle_gamma 104
loop_
_atom_site_label
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 -0.10 0.30 1.20
""",
        encoding="utf-8",
    )
    crystal = read_cif_crystal(str(path))
    frac = crystal.sites_asym[0].frac
    lattice = crystal.cell.frac_to_cart
    a, b, c = 6.0, 7.0, 8.0
    ca, cb, cg = np.cos(np.deg2rad([75.0, 81.0, 104.0]))
    expected_metric = [[a * a, a * b * cg, a * c * cb], [a * b * cg, b * b, b * c * ca], [a * c * cb, b * c * ca, c * c]]
    np.testing.assert_allclose(lattice @ lattice.T, expected_metric, atol=1e-12)
    assert np.linalg.det(lattice) > 0
    np.testing.assert_allclose(crystal.cell.cart_to_fractional(crystal.cell.frac_to_cartesian(frac)), frac, atol=1e-12)


def test_all_missing_coordinates_fail_instead_of_synthesizing_atoms(tmp_path):
    path = tmp_path / "invalid.cif"
    path.write_text(
        """data_invalid
loop_
_atom_site_label
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 ? 0 .
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="_atom_site"):
        read_cif_crystal(str(path))


def test_dispatch_keeps_reported_bond_in_a_multiblock_cif(tmp_path):
    from molecule_editor.io.file_dispatcher import read_molecules_for_path

    block = """_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_space_group_name_H-M_alt 'P 1'
loop_
_atom_site_label
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 0.1 0.4 0.5
C2 0.32 0.4 0.5
loop_
_geom_bond_atom_site_label_1
_geom_bond_atom_site_label_2
_geom_bond_distance
C1 C2 2.2
"""
    path = tmp_path / "multiblock.cif"
    path.write_text(f"data_one\n{block}\ndata_two\n{block}", encoding="utf-8")
    opened, lazy = read_molecules_for_path(path)
    assert len(opened.bonds) == 1
    assert opened.bonds[0].provenance == "cif_reported"
    assert lazy.metadata["crystal_lazy_placeholder"] is True
