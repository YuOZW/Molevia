from __future__ import annotations

import pytest

from molecule_editor.core.calculation_input import (
    CalculationInput,
    Coordinate,
    GaussianOptions,
    JobStep,
    JobType,
    ModRedundantBlock,
    Program,
    TDOptions,
    validate_calculation_input,
)
from molecule_editor.core.models import Atom, Bond, Molecule
from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=False, disable_vtk_render=True)


def _water_calc(*, charge: int = 0, multiplicity: int = 1, options: GaussianOptions | None = None, job_type: JobType = JobType.OPTIMIZATION) -> CalculationInput:
    return CalculationInput(
        program=Program.GAUSSIAN,
        title="water",
        charge=charge,
        multiplicity=multiplicity,
        coordinates=(
            Coordinate("O", 0.0, 0.0, 0.0),
            Coordinate("H", 0.0, 0.0, 0.96),
            Coordinate("H", 0.92, 0.0, -0.28),
        ),
        steps=(JobStep(job_type=job_type, gaussian_options=options or GaussianOptions()),),
    )


def _water_molecule() -> Molecule:
    return Molecule(
        name="water",
        path="water.xyz",
        atoms=[
            Atom("O", 0.0, 0.0, 0.0),
            Atom("H", 0.0, 0.0, 0.96),
            Atom("H", 0.92, 0.0, -0.28),
        ],
        bonds=[Bond(0, 1, 1), Bond(0, 2, 1)],
    )


def _codes(calc: CalculationInput) -> set[str]:
    return {issue.code for issue in validate_calculation_input(calc).issues}


def test_charge_multiplicity_parity_is_validated_for_gaussian_inputs() -> None:
    result = validate_calculation_input(_water_calc(multiplicity=2))
    assert result.has_errors
    assert "charge_multiplicity.parity" in {issue.code for issue in result.errors}

    cation_doublet = _water_calc(charge=1, multiplicity=2)
    assert "charge_multiplicity.parity" not in _codes(cation_doublet)


def test_gaussian_method_and_basis_missing_are_reported_before_input_generation() -> None:
    calc = _water_calc(options=GaussianOptions(method="", basis=""))
    result = validate_calculation_input(calc)
    codes = {issue.code for issue in result.warnings}
    assert "gaussian.method.missing" in codes
    assert "gaussian.basis.missing" in codes


def test_job_option_conflicts_and_required_job_conditions_are_reported() -> None:
    calc = _water_calc(
        job_type=JobType.ENERGY,
        options=GaussianOptions(opt_option="CalcFC", freq_option="Raman", modredundant=ModRedundantBlock.from_text("B 1 2 F")),
    )
    codes = _codes(calc)
    assert "gaussian.opt_option.unused" in codes
    assert "gaussian.freq_option.unused" in codes
    assert "gaussian.modredundant.unused" in codes

    scan = _water_calc(job_type=JobType.SCAN, options=GaussianOptions(modredundant=ModRedundantBlock()))
    assert "gaussian.scan.modredundant.missing" in _codes(scan)

    td = _water_calc(job_type=JobType.TD, options=GaussianOptions(td=TDOptions(enabled=True, nstates=2, root=3)))
    assert "td.root" in {issue.code for issue in validate_calculation_input(td).errors}


def test_valid_gaussian_input_has_no_validation_issues() -> None:
    valid = _water_calc(options=GaussianOptions(method="B3LYP", basis="6-31G(d)"))
    result = validate_calculation_input(valid)
    assert result.issues == ()


def test_dialog_validation_panel_updates_non_blockingly(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(_water_molecule())
    try:
        dialog.program_combo.setCurrentText("Gaussian")
        dialog.gaussian_method_combo.setEditText("")
        dialog.basis_combo.setEditText("")
        dialog.multiplicity_spin.setValue(2)
        dialog.job_combo.setCurrentText("Scan")
        dialog.scan_modredundant_edit.setPlainText("")
        dialog.update_input_text()

        summary = dialog.validation_summary_edit.toPlainText()
        assert "GAUSSIAN.METHOD.MISSING" in summary.upper()
        assert "GAUSSIAN.BASIS.MISSING" in summary.upper()
        assert "CHARGE_MULTIPLICITY.PARITY" in summary.upper()
        assert "GAUSSIAN.SCAN.MODREDUNDANT.MISSING" in summary.upper()
        # The panel is non-blocking: a preview widget still exists and contains either
        # the draft input or the validation error summary from the preview path.
        assert dialog.input_text_edit.toPlainText().strip()
    finally:
        dialog.close()
