from __future__ import annotations

import numpy as np
import pytest
from types import SimpleNamespace

from molecule_editor.core.models import Bond
from molecule_editor.crystal.custom_packing import build_packing_molecule
from molecule_editor.crystal.display_ranges import subset_bonds
from molecule_editor.crystal.models import CrystalBondRecord, CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule, build_selected_complete_molecules


def _crystal():
    return CrystalStructure(
        "provenance", "", UnitCell.from_parameters(10, 10, 10, 90, 90, 90),
        [CrystalSite(label, element, np.asarray([x, 0.2, 0.3])) for label, element, x in (
            ("C1", "C", 0.10), ("C2", "C", 0.23), ("O1", "O", 0.65), ("H1", "H", 0.74),
        )],
        [SymmetryOperation(0, np.eye(3), np.zeros(3), "x,y,z")],
        geom_bonds=[CrystalBondRecord("C1", "C2", 1.3, ".", ".")],
    )


@pytest.mark.parametrize("mode", ["asymmetric", "complete_asymmetric_molecules", "unit_cell", "packing_2x2x2", "custom"])
def test_crystal_bond_provenance_survives_display_and_replication(mode):
    crystal = _crystal()
    mol = build_packing_molecule(crystal, 2, 1, 1) if mode == "custom" else build_display_molecule(crystal, mode)
    records = mol.metadata["crystal_instances"]
    assert mol.bonds
    for bond in mol.bonds:
        labels = {records[bond.i]["label"], records[bond.j]["label"]}
        assert bond.provenance == ("cif_reported" if labels == {"C1", "C2"} else "inferred")


def test_selected_complete_and_subset_preserve_reported_and_user_override_provenance():
    mol = build_display_molecule(_crystal(), "unit_cell")
    selected = build_selected_complete_molecules(mol, [0])
    assert len(selected.bonds) == 1
    assert selected.bonds[0].provenance == "cif_reported"
    custom = Bond(2, 4, 2, provenance="user_override")
    [subset] = subset_bonds([custom], [4, 2])
    assert (subset.i, subset.j, subset.order, subset.provenance) == (1, 0, 2, "user_override")
    assert subset == Bond(1, 0, 2)


def test_geometry_history_restores_bond_provenance_and_accepts_legacy_snapshots():
    from molecule_editor.core.edit_history import current_matches_snapshot, make_snapshot, restore_snapshot_data

    mol = build_display_molecule(_crystal(), "asymmetric")
    mol.metadata["chem_annotations"] = {"preserve": "annotation"}
    original = make_snapshot(mol)
    assert current_matches_snapshot(mol, original)
    mol.bonds[0].provenance = "user_override"
    assert not current_matches_snapshot(mol, original)
    restore_snapshot_data(mol, original)
    assert mol.bonds[0].provenance == "cif_reported"
    assert mol.metadata["chem_annotations"] == {"preserve": "annotation"}
    restore_snapshot_data(mol, original[:2])
    assert mol.bonds[0].provenance is None
    assert current_matches_snapshot(mol, original[:2])


def test_selected_bond_edit_marks_override_and_undo_restores_report():
    from molecule_editor.core.edit_history import make_snapshot, restore_snapshot_data
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    mol = build_display_molecule(_crystal(), "asymmetric")
    snapshots = []
    view = SimpleNamespace(
        molecule=mol, selected_atoms=[0, 1], begin_edit=lambda: snapshots.append(make_snapshot(mol)),
        refresh_scene=lambda **kwargs: None, molecule_modified=SimpleNamespace(emit=lambda: None),
    )
    assert VTKMoleculeView.set_selected_bond_order(view, 2)
    assert mol.bonds[0].order == 2 and mol.bonds[0].provenance == "user_override"
    restore_snapshot_data(mol, snapshots.pop())
    assert mol.bonds[0].order == 1 and mol.bonds[0].provenance == "cif_reported"


def test_python_fallback_keeps_bonds_in_large_crystal_view(monkeypatch):
    from molecule_editor.crystal import display_connectivity
    from molecule_editor.crystal.models import CrystalAtomInstance

    monkeypatch.setattr(display_connectivity, "infer_covalent_display_bonds_native", lambda *args, **kwargs: None)
    instances = []
    for cell in range(1001):
        for index, offset in enumerate((0.0, 1.4)):
            point = np.asarray([cell * 4.0 + offset, 0.0, 0.0])
            instances.append(CrystalAtomInstance(index, 0, (cell, 0, 0), point, point, "C", f"C{index}"))
    bonds = display_connectivity.infer_display_bonds(instances)
    assert len(bonds) == 1001
    assert all(bond.provenance == "inferred" for bond in bonds)
