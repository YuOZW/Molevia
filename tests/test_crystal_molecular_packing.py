from __future__ import annotations

from pathlib import Path
from importlib import import_module

import numpy as np
import pytest

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule


def _identity() -> SymmetryOperation:
    return SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")


def _split_boundary_crystal() -> CrystalStructure:
    return CrystalStructure(
        name="split",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[
            CrystalSite("C1", "C", np.asarray([0.95, 0.5, 0.5], dtype=float)),
            CrystalSite("C2", "C", np.asarray([0.05, 0.5, 0.5], dtype=float)),
        ],
        symmetry_ops=[_identity()],
    )


def test_cif_file_opens_as_asymmetric_unit_first(tmp_path: Path) -> None:
    cif = tmp_path / "symmetry_pair.cif"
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
'x+1/2,y,z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 C 0.10 0.20 0.30
""".strip(),
        encoding="utf-8",
    )

    read_structure_file = import_module("molecule_editor.core." + "molecule_io").read_structure_file
    mol = read_structure_file(str(cif))[0]

    assert mol.metadata["crystal_display_mode"] == "asymmetric"
    assert len(mol.atoms) == 1


def test_packing_1x1x1_adds_symmetry_mates_after_asymmetric_load() -> None:
    shifted = SymmetryOperation(2, np.eye(3), np.asarray([0.5, 0.0, 0.0], dtype=float), "x+1/2,y,z")
    crystal = CrystalStructure(
        name="symmetry_pair",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.10, 0.20, 0.30], dtype=float))],
        symmetry_ops=[_identity(), shifted],
    )

    asym = build_display_molecule(crystal, "asymmetric")
    packed = build_display_molecule(crystal, "packing_1x1x1")

    assert len(asym.atoms) == 1
    assert len(packed.atoms) == 2
    assert sorted(round(atom.x, 6) for atom in packed.atoms) == [1.0, 6.0]
    assert packed.metadata["crystal_cell_ranges"] == ((0, 1), (0, 1), (0, 1))


def test_unit_cell_packing_preserves_complete_molecule_across_boundary() -> None:
    crystal = _split_boundary_crystal()

    mol = build_display_molecule(crystal, "packing_1x1x1")

    assert len(mol.atoms) == 2
    assert len(mol.bonds) == 1
    xs = sorted(atom.x for atom in mol.atoms)
    assert xs[0] == pytest.approx(9.5)
    assert xs[1] == pytest.approx(10.5)
    assert mol.metadata["crystal_display_mode"] == "packing_1x1x1"
