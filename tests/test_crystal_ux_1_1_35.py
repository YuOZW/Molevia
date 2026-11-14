from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.crystal.cif_reader import read_cif_crystal
from molecule_editor.crystal.custom_packing import build_packing_molecule
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.spacegroup_symmetry import resolve_space_group_symmetry


def test_space_group_number_generates_symmetry_instead_of_using_cif_identity_only(tmp_path) -> None:
    cif = tmp_path / "p_minus_1.cif"
    cif.write_text(
        """
data_test
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_IT_number 2
loop_
_space_group_symop_operation_xyz
'x,y,z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 C 0.1 0.2 0.3
""".strip(),
        encoding="utf-8",
    )

    crystal = read_cif_crystal(str(cif))
    mol = build_packing_molecule(crystal, 1, 1, 1)
    fracs = sorted(tuple(round(float(v), 2) for v in rec["frac"]) for rec in mol.metadata["crystal_instances"])

    assert crystal.metadata["symmetry_source"] == "space_group_generated"
    assert len(crystal.symmetry_ops) == 2
    assert fracs == [(0.1, 0.2, 0.3), (0.9, 0.8, 0.7)]


def test_resolved_symmetry_always_keeps_identity_operation_first() -> None:
    ops, metadata = resolve_space_group_symmetry("P -1", 2, ["-x,-y,-z"])

    assert metadata["symmetry_source"] == "space_group_generated"
    assert ops[0].text == "x,y,z"
    assert np.allclose(ops[0].rotation, np.eye(3))
    assert any(op.text != "x,y,z" for op in ops[1:])


def test_custom_packing_keeps_original_asymmetric_image_when_symmetry_expands() -> None:
    crystal = CrystalStructure(
        name="p-1",
        path="",
        cell=UnitCell.from_parameters(10, 10, 10, 90, 90, 90),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.1, 0.2, 0.3], dtype=float))],
        symmetry_ops=[
            SymmetryOperation(0, np.eye(3), np.zeros(3), "x,y,z"),
            SymmetryOperation(1, -np.eye(3), np.zeros(3), "-x,-y,-z"),
        ],
        space_group_name="P -1",
        space_group_number=2,
    )

    mol = build_packing_molecule(crystal, 1, 1, 1)
    records = mol.metadata["crystal_instances"]
    identity_records = [rec for rec in records if int(rec["symop_index"]) == 0]
    inverted_records = [rec for rec in records if int(rec["symop_index"]) == 1]

    assert len(identity_records) == 1
    assert len(inverted_records) == 1
    assert tuple(round(float(v), 2) for v in identity_records[0]["frac"]) == (0.1, 0.2, 0.3)


def test_disorder_dialog_default_selects_all_candidates() -> None:
    pytest.importorskip("PySide6")
    from PySide6 import QtWidgets
    from molecule_editor.gui.crystal.disorder_dialogs import CrystalDisorderDialogsMixin

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    mixin = CrystalDisorderDialogsMixin()
    widget = mixin._make_disorder_multi_list(
        None,
        ["1", "2"],
        selected_values=None,
        legacy_value="",
        include_unset=False,
        default_all=mixin._disorder_filter_is_unrestricted({}, "group"),
        tooltip="",
    )
    selected = [item.data(0x0100) for item in widget.selectedItems()]

    assert "" in selected
    assert "1" in selected
    assert "2" in selected
    widget.deleteLater()
    _ = app
