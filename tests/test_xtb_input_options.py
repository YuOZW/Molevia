from molecule_editor.core.calculation_input import CalculationInput, Coordinate, JobStep, Program, XtbOptions
from molecule_editor.core.xtb_input_writer import xtb_command_line, xtb_control_text, xtb_preview_text


def test_xtb_constraints_and_md_are_reflected_in_preview() -> None:
    calc = CalculationInput(
        program=Program.XTB,
        title="water",
        coordinates=(Coordinate("O", 0, 0, 0), Coordinate("H", 0, 0, 1), Coordinate("H", 0, 1, 0)),
        steps=(JobStep(xtb_options=XtbOptions(constraints=("distance: 1, 2, auto",), md_enabled=True, md_temperature=350.0)),),
    )
    assert "$constrain" in xtb_control_text(calc)
    command = xtb_command_line(calc, xyz_name="water.xyz", input_name="water.xcontrol")
    assert "--md" in command
    assert "--input" in command
    preview = xtb_preview_text(calc, xyz_name="water.xyz")
    assert "water.xcontrol" in preview
