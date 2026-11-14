from __future__ import annotations

import pytest

from molecule_editor.core.modredundant import (
    InternalCoordinateKind,
    ModRedundantAction,
    ModRedundantEntry,
    entry_from_selection,
)
from molecule_editor.core.models import Atom, Bond, Molecule
from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=False, disable_vtk_render=True)


def _butane_like() -> Molecule:
    return Molecule(
        name="butane_like",
        path="butane_like.xyz",
        atoms=[
            Atom("C", 0.0, 0.0, 0.0),
            Atom("C", 1.54, 0.0, 0.0),
            Atom("C", 2.54, 1.0, 0.0),
            Atom("C", 3.54, 1.0, 1.0),
            Atom("H", -0.7, 0.0, 0.0),
            Atom("H", -0.7, 0.9, 0.0),
        ],
        bonds=[Bond(0, 1, 1), Bond(1, 2, 1), Bond(2, 3, 1), Bond(0, 4, 1), Bond(0, 5, 1)],
    )


def test_modredundant_entries_support_freeze_and_scan_from_atom_counts() -> None:
    atom_freeze = entry_from_selection([0], action=ModRedundantAction.FREEZE)
    assert atom_freeze.kind == InternalCoordinateKind.ATOM
    assert atom_freeze.to_gaussian_line() == "X 1 F"

    bond_freeze = entry_from_selection([0, 1], action=ModRedundantAction.FREEZE)
    angle_scan = entry_from_selection([0, 1, 2], action=ModRedundantAction.SCAN, steps=12, step_size=2.5)
    dihedral_scan = entry_from_selection([0, 1, 2, 3], action="scan", steps=18, step_size=10.0)

    assert bond_freeze.to_gaussian_line() == "B 1 2 F"
    assert angle_scan.to_gaussian_line() == "A 1 2 3 S 12 2.5"
    assert dihedral_scan.to_gaussian_line() == "D 1 2 3 4 S 18 10"
    assert ModRedundantEntry.parse("X 1 F") == atom_freeze


def test_constraints_editor_model_creates_selection_based_constraints_and_scans() -> None:
    from molecule_editor.gui.constraints_editor import ConstraintsEditorModel

    model = ConstraintsEditorModel(_butane_like())
    model.add_constraint_from_selection([0, 1])
    model.add_scan_from_selection([0, 1, 2], steps=9, step_size=3.0)
    model.add_scan_from_selection([0, 1, 2, 3], steps=36, step_size=10.0)
    model.freeze_atom(4)

    assert model.as_text().splitlines() == [
        "B 1 2 F",
        "A 1 2 3 S 9 3",
        "D 1 2 3 4 S 36 10",
        "X 5 F",
    ]
    assert model.has_scan_entries()
    assert "ModRedundantプレビュー" in model.preview_text()


def test_constraints_editor_dialog_updates_preview_from_selected_atoms(qt_app) -> None:
    from molecule_editor.gui.constraints_editor import ConstraintsEditorDialog

    dialog = ConstraintsEditorDialog(_butane_like(), selected_atoms=[0, 1, 2, 3])
    try:
        assert dialog.atom_edit.objectName() == "modredundant_atom_indices_editor"
        assert dialog.action_combo.objectName() == "modredundant_action_selector"
        assert dialog.steps_spin.objectName() == "modredundant_scan_steps_editor"
        assert dialog.step_size_spin.objectName() == "modredundant_scan_step_size_editor"
        dialog.action_combo.setCurrentText("Scan")
        dialog.steps_spin.setValue(24)
        dialog.step_size_spin.setValue(7.5)
        dialog.add_entry_from_widgets()

        text = dialog.text()
        assert "D 1 2 3 4 S 24 7.5" in text
        assert "D 1 2 3 4 S 24 7.5" in dialog.preview_edit.toPlainText()
        assert dialog.has_scan_entries()
    finally:
        dialog.close()


def test_calculation_setup_dialog_syncs_modredundant_to_route_and_input_preview(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(_butane_like())
    try:
        dialog.program_combo.setCurrentText("Gaussian")
        dialog.job_combo.setCurrentText("Opt")
        dialog._apply_modredundant_text("B 1 2 F\nD 1 2 3 4 S 12 10.0")
        qt_app.processEvents()

        assert dialog.job_combo.currentText() == "Scan"
        assert dialog.scan_modredundant_edit.toPlainText().splitlines() == ["B 1 2 F", "D 1 2 3 4 S 12 10.0"]
        input_preview = dialog.input_text_edit.toPlainText()
        assert "Opt=ModRedundant" in input_preview or "Opt=(ModRedundant)" in input_preview
        assert "D 1 2 3 4 S 12 10.0" in dialog.input_text_edit.toPlainText()
        assert "GAUSSIAN.SCAN.MODREDUNDANT.MISSING" not in dialog.validation_summary_edit.toPlainText().upper()
    finally:
        dialog.close()
