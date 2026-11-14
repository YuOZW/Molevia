from pathlib import Path
import warnings

from molecule_editor.crystal.cif_reader import read_cif_crystal
from molecule_editor.crystal.standardize import summarize_standardization


def test_standardization_summary_is_structured(tmp_path: Path):
    cif = tmp_path / "p1.cif"
    cif.write_text(
        """
data_p1
_cell_length_a 5
_cell_length_b 6
_cell_length_c 7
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
C1 C 0.0 0.0 0.0
O1 O 0.3 0.3 0.3
""".strip(),
        encoding="utf-8",
    )
    crystal = read_cif_crystal(str(cif))
    summary = summarize_standardization(crystal)
    data = summary.as_dict()
    assert "available" in data
    assert "message" in data


def test_standardization_does_not_emit_spglib_deprecation_warning(tmp_path: Path):
    cif = tmp_path / "p1_warning.cif"
    cif.write_text(
        """
data_p1
_cell_length_a 5
_cell_length_b 6
_cell_length_c 7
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
C1 C 0.0 0.0 0.0
O1 O 0.3 0.3 0.3
""".strip(),
        encoding="utf-8",
    )
    crystal = read_cif_crystal(str(cif))
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always", DeprecationWarning)
        summarize_standardization(crystal)
    spglib_warnings = [w for w in captured if "OLD_ERROR_HANDLING" in str(w.message)]
    assert spglib_warnings == []
