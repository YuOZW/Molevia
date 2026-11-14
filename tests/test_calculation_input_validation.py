from molecule_editor.core.calculation_input import (
    CalculationInput,
    ConstraintOrScan,
    GaussianOptions,
    JobStep,
    JobType,
    Program,
    TDOptions,
    XtbOptions,
    validate_calculation_input,
)


def test_validation_rejects_td_root_larger_than_states():
    calc = CalculationInput(
        program=Program.GAUSSIAN,
        steps=(JobStep(gaussian_options=GaussianOptions(td=TDOptions(enabled=True, nstates=2, root=3))),),
    )
    result = validate_calculation_input(calc)
    assert result.has_errors
    assert any(issue.code == "td.root" for issue in result.errors)


def test_validation_rejects_invalid_xtb_parallel():
    calc = CalculationInput(
        program=Program.XTB,
        steps=(JobStep(xtb_options=XtbOptions(parallel=0)),),
    )
    result = validate_calculation_input(calc)
    assert result.has_errors
    assert any(issue.code == "xtb.parallel" for issue in result.errors)


def test_constraint_or_scan_roundtrip_zero_based_indices():
    parsed = ConstraintOrScan.parse("B 1 2 S 20 0.05")
    assert parsed is not None
    assert parsed.atom_indices == (0, 1)
    assert parsed.steps == 20
    assert parsed.step_size == 0.05
    assert parsed.to_gaussian_line() == "B 1 2 S 20 0.05"
