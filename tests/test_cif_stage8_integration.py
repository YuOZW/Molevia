from pathlib import Path

from molecule_editor.crystal.cif_reader import read_cif_crystal
from molecule_editor.crystal.packing import build_display_molecule


def test_stage8_cif_metadata_contains_disorder_adp_and_symmetry(tmp_path: Path):
    cif = tmp_path / "disorder_adp.cif"
    cif.write_text(
        """
data_demo
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P 1'
_space_group_IT_number 1
loop_
_space_group_symop_operation_xyz
'x,y,z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
_atom_site_disorder_assembly
_atom_site_disorder_group
_atom_site_U_iso_or_equiv
C1A C 0.1 0.2 0.3 0.60 A 1 0.02
C1B C 0.2 0.2 0.3 0.40 A 2 0.02
O1 O 0.5 0.5 0.5 1.00 . . 0.01
loop_
_atom_site_aniso_label
_atom_site_aniso_U_11
_atom_site_aniso_U_22
_atom_site_aniso_U_33
_atom_site_aniso_U_12
_atom_site_aniso_U_13
_atom_site_aniso_U_23
C1A 0.02 0.03 0.04 0 0 0
""".strip(),
        encoding="utf-8",
    )
    crystal = read_cif_crystal(str(cif))
    meta = crystal.metadata
    assert meta["disorder_summary"]["partial_occupancy_sites"] == 2
    assert meta["adp_summary"]["anisotropic_sites"] == 1
    assert meta["symmetry_operations"][0]["text"] == "x,y,z"
    assert any(w["code"] == "partial_occupancy" for w in meta["read_warnings"])

    mol = build_display_molecule(crystal, "asymmetric")
    records = mol.metadata["crystal_instances"]
    assert records[0]["symmetry_code"] == "1_555"
    assert records[0]["symop_text"] == "x,y,z"
