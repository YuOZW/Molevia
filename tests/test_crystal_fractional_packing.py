from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.parser_progress import ParserCancellationToken, ParserCancelledError
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule
from molecule_editor.crystal.packing_workflow import (
    apply_fractional_packing_to_molecule,
    build_crystallographic_view_plan,
    build_fractional_packing_molecule,
    capture_packing_state,
    restore_packing_state,
)


def _split_molecule():
    return CrystalStructure(
        "boundary", "", UnitCell.from_parameters(10, 10, 10, 90, 90, 90),
        [CrystalSite("C1", "C", np.array([0.95, 0.5, 0.5])),
         CrystalSite("C2", "C", np.array([0.05, 0.5, 0.5])),
         CrystalSite("H1", "H", np.array([0.13, 0.5, 0.5]))],
        [SymmetryOperation(0, np.eye(3), np.zeros(3), "x,y,z")],
    )


@pytest.mark.parametrize("rule, expected", [("centroid", 3), ("any", 6), ("all", 0), ("atoms", 3)])
def test_fractional_inclusion_rules_at_boundary(rule, expected):
    mol = build_fractional_packing_molecule(_split_molecule(), ((0, 1),) * 3, inclusion=rule)
    assert len(mol.atoms) == expected
    if rule != "atoms":
        for bond in mol.bonds:
            assert np.linalg.norm(np.array(mol.atoms[bond.i].pos()) - mol.atoms[bond.j].pos()) < 1.1
    assert mol.metadata["crystal_packing_bounds_convention"] == "lower_inclusive_upper_exclusive"


def test_centroid_uses_source_heavy_atoms_and_survives_hiding_hydrogens():
    mol = build_display_molecule(_split_molecule(), "asymmetric")
    apply_fractional_packing_to_molecule(mol, ((0, 1),) * 3)
    before = [tuple(record["frac"]) for record in mol.metadata["crystal_instances"]]
    mol.metadata["crystal_figure_state"] = {"hydrogen_mode": "none"}
    apply_fractional_packing_to_molecule(mol, ((0, 1),) * 3)
    assert before == [tuple(record["frac"]) for record in mol.metadata["crystal_instances"]]
    assert max(atom.x for atom in mol.atoms if atom.symbol == "C") < 1


def test_fractional_box_handles_distant_cells_and_restores_rule():
    mol = build_display_molecule(_split_molecule(), "asymmetric")
    bounds = ((7, 8), (3, 4), (-4, -3))
    apply_fractional_packing_to_molecule(mol, bounds, inclusion="centroid")
    state = capture_packing_state(mol)
    coords = np.array([record["frac"] for record in mol.metadata["crystal_instances"]])
    np.testing.assert_allclose(coords[:2].mean(axis=0), [7, 3.5, -3.5])
    apply_fractional_packing_to_molecule(mol, ((0, 1),) * 3, inclusion="atoms")
    restore_packing_state(mol, state)
    assert mol.metadata["crystal_packing_inclusion"] == "centroid"
    np.testing.assert_allclose([record["frac"] for record in mol.metadata["crystal_instances"]], coords)


def test_fractional_complete_rule_completes_symmetry_half_molecule():
    crystal = _split_molecule()
    crystal.sites_asym = [CrystalSite("C1", "C", np.array([0.075, 0.5, 0.5]))]
    crystal.symmetry_ops.append(SymmetryOperation(1, -np.eye(3), np.zeros(3), "-x,-y,-z"))
    mol = build_fractional_packing_molecule(crystal, ((0, 1),) * 3)
    assert len(mol.atoms) == 2
    assert len(mol.bonds) == 1
    assert np.linalg.norm(np.array(mol.atoms[0].pos()) - mol.atoms[1].pos()) == pytest.approx(1.5)


def test_fractional_packing_cancellation_and_invalid_bounds():
    token = ParserCancellationToken()
    token.cancel()
    with pytest.raises(ParserCancelledError):
        build_fractional_packing_molecule(_split_molecule(), ((0, 1),) * 3,
                                         options=DocumentLoadOptions(parser_cancel_token=token))
    with pytest.raises(ValueError):
        build_fractional_packing_molecule(_split_molecule(), ((0, 0), (0, 1), (0, 1)))


def test_fractional_packing_reports_total_before_expansion_can_be_cancelled():
    token = ParserCancellationToken()
    steps = []

    def cancel_on_progress(*, phase, current, total, **_):
        if phase == "fractional_packing":
            steps.append((current, total))
            if current:
                token.cancel()

    options = DocumentLoadOptions(parser_cancel_token=token, parser_progress_callback=cancel_on_progress)
    with pytest.raises(ParserCancelledError):
        build_fractional_packing_molecule(_split_molecule(), ((0, 8), (0, 8), (0, 8)), options=options)
    assert steps == [(0, 512), (128, 512)]


@pytest.mark.parametrize("inclusion", ["centroid", "any", "all"])
def test_complete_fractional_rules_reject_identity_periodic_network(inclusion):
    crystal = _split_molecule()
    crystal.cell = UnitCell.from_parameters(1.5, 10, 10, 90, 90, 90)
    crystal.sites_asym = [CrystalSite("C1", "C", np.array([0.25, 0.5, 0.5]))]
    with pytest.raises(ValueError, match="周期"):
        build_fractional_packing_molecule(crystal, ((0, 1),) * 3, inclusion=inclusion)
    preview = build_fractional_packing_molecule(crystal, ((0, 1),) * 3, inclusion="atoms")
    assert len(preview.atoms) == 1


def test_direct_and_reciprocal_directions_differ_in_oblique_cell():
    crystal = _split_molecule()
    crystal.cell = UnitCell.from_parameters(6, 7, 8, 75, 81, 104)
    direct = build_crystallographic_view_plan(crystal, (1, 0, 0))
    reciprocal = build_crystallographic_view_plan(crystal, (1, 0, 0), mode="reciprocal")
    opposite = build_crystallographic_view_plan(crystal, (1, 0, 0), mode="reciprocal", side=-1)
    assert not np.allclose(direct.camera_direction, reciprocal.camera_direction)
    np.testing.assert_allclose(np.dot(reciprocal.camera_direction, crystal.cell.frac_to_cart[1]), 0, atol=1e-12)
    np.testing.assert_allclose(np.dot(reciprocal.camera_direction, crystal.cell.frac_to_cart[2]), 0, atol=1e-12)
    np.testing.assert_allclose(opposite.camera_direction, -np.array(reciprocal.camera_direction))
    assert reciprocal.as_dict()["projection"] == "orthographic"
    with pytest.raises(ValueError):
        build_crystallographic_view_plan(crystal, (0, 0, 0))


def test_crystallographic_camera_dialog_applies_reciprocal_side_and_projection():
    from PySide6 import QtCore, QtTest, QtWidgets
    from tests.qt_test_utils import make_qt_app
    from molecule_editor.gui.main_window import MainWindow

    make_qt_app(require_vtk=True)
    crystal = _split_molecule()
    crystal.cell = UnitCell.from_parameters(6, 7, 8, 75, 81, 104)
    mol = build_display_molecule(crystal, "asymmetric")
    original = [atom.pos() for atom in mol.atoms]
    window = MainWindow()
    try:
        window._add_molecule(mol, activate=True)

        def choose():
            dialog = QtWidgets.QApplication.activeModalWidget()
            mode = dialog.findChild(QtWidgets.QComboBox, "crystal_view_direction_mode")
            side = dialog.findChild(QtWidgets.QComboBox, "crystal_view_camera_side")
            mode.setFocus()
            QtTest.QTest.keyClick(mode, QtCore.Qt.Key_End)
            side.setFocus()
            QtTest.QTest.keyClick(side, QtCore.Qt.Key_End)
            button = dialog.findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.Ok)
            QtTest.QTest.mouseClick(button, QtCore.Qt.LeftButton)

        QtCore.QTimer.singleShot(0, choose)
        window.show_crystallographic_view_dialog()
        plan = mol.metadata["crystal_view_axis_plan"]
        assert plan["direction_mode"] == "reciprocal"
        assert plan["camera_side"] == -1
        assert window.view.renderer.GetActiveCamera().GetParallelProjection()
        assert window.view.camera_projection_mode == "Orthographic"
        assert [atom.pos() for atom in mol.atoms] == original
    finally:
        window.close()
