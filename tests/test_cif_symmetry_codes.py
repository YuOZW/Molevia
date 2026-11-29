import numpy as np

from molecule_editor.crystal.cif_reader import parse_cif_symmetry_code, read_cif_crystal
from molecule_editor.crystal.initial_display import build_initial_cif_display_molecule
from molecule_editor.crystal.packing import build_display_molecule
from molecule_editor.crystal.spacegroup_symmetry import display_symmetry_code_formatter, resolve_cif_symmetry_reference, resolve_space_group_symmetry


def test_parse_cif_symmetry_code():
    parsed = parse_cif_symmetry_code("2_565")
    assert parsed == (1, (0, 1, 0))
    assert parse_cif_symmetry_code(".") is None


def test_cif_reference_uses_declared_operation_ids_and_translation(tmp_path):
    path = tmp_path / "setting.cif"
    path.write_text(
        """data_setting
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_space_group_IT_number 2
loop_
_space_group_symop_id
_space_group_symop_operation_xyz
7 '-x+1/2,-y,-z'
4 'x+1,y,z'
loop_
_atom_site_label
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 0.21 0.3 0.4
""",
        encoding="utf-8",
    )

    crystal = read_cif_crystal(str(path))
    assert crystal.metadata["symmetry_source"] == "cif_operation_list"
    assert any(warning.code == "symmetry_setting_conflict" for warning in crystal.read_warnings)
    site = crystal.sites_asym[0]
    op_index, shift = resolve_cif_symmetry_reference(crystal, "7_645")
    np.testing.assert_allclose(crystal.symmetry_ops[op_index].apply(site.frac) + shift, [1.29, -1.3, -0.4])
    assert resolve_cif_symmetry_reference(crystal, "4_555") == (0, (1, 0, 0))
    assert resolve_cif_symmetry_reference(crystal, "1_555") is None
    assert resolve_cif_symmetry_reference(crystal, "?") is None
    initial = build_initial_cif_display_molecule(crystal)
    assert initial.metadata["crystal_instances"][0]["symmetry_code"] == "4_455"
    expanded = build_display_molecule(crystal, "asu_symmetry_packing_2x2x2")
    for record in expanded.metadata["crystal_instances"]:
        assert resolve_cif_symmetry_reference(crystal, record["symmetry_code"]) == (
            record["symop_index"], record["cell_shift"],
        )
    formatter = display_symmetry_code_formatter(crystal)
    assert formatter(0, (10, -2, 0)) == "x,y,z [+10,-2,+0]"


def test_legacy_cif_explicit_subset_maps_to_generated_order(tmp_path):
    path = tmp_path / "legacy.cif"
    path.write_text(
        """data_legacy
_space_group_name_Hall '-P 1'
loop_
_symmetry_equiv_pos_site_id
_symmetry_equiv_pos_as_xyz
8 '-x,-y,-z'
loop_
_atom_site_label
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 0 0.1 0.2
""",
        encoding="utf-8",
    )

    crystal = read_cif_crystal(str(path))
    assert crystal.metadata["symmetry_source"] == "space_group_generated"
    assert len(crystal.symmetry_ops) == 2
    assert resolve_cif_symmetry_reference(crystal, "8") == (1, (0, 0, 0))
    formatter = display_symmetry_code_formatter(crystal)
    assert formatter(0, (0, 0, 0)) == "x,y,z [+0,+0,+0]"


def test_hall_token_spacing_and_axis_marks_distinguish_settings():
    twofold, _ = resolve_space_group_symmetry(None, None, hall="P 3 2")
    screw, _ = resolve_space_group_symmetry(None, None, hall="P 32")
    mirror_one, _ = resolve_space_group_symmetry(None, None, hall="P 3 -2")
    mirror_two, _ = resolve_space_group_symmetry(None, None, hall='P 3 -2"')

    assert len(twofold) == 6
    assert len(screw) == 3
    assert {op.text for op in mirror_one} != {op.text for op in mirror_two}
