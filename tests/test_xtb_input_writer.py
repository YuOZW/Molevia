from molecule_editor.core.calculation_input import CalculationInput, Coordinate, JobStep, JobType, Program, XtbOptions
from molecule_editor.core.xtb_input_writer import xtb_command_line, xtb_preview_text, xtb_run_args, xyz_text


def _calc():
    return CalculationInput(
        program=Program.XTB,
        title="water",
        charge=-1,
        multiplicity=2,
        coordinates=(Coordinate("O", 0, 0, 0), Coordinate("H", 0.8, 0, 0), Coordinate("H", -0.2, 0.7, 0)),
        steps=(
            JobStep(
                job_type=JobType.OPT_FREQ,
                xtb_options=XtbOptions(
                    method="GFN1-xTB",
                    solvent_method="ALPB",
                    solvent="water",
                    opt_level="tight",
                    parallel=6,
                    accuracy=0.5,
                    electronic_temperature=500,
                    iterations=99,
                    gradient=True,
                    extra_flags=("--json",),
                ),
            ),
        ),
    )


def test_xtb_run_args_and_command_line():
    args = xtb_run_args(_calc(), xyz_name="water.xyz")
    assert args[:3] == ["water.xyz", "--gfn", "1"]
    assert "--chrg" in args and "-1" in args
    assert "--uhf" in args and "1" in args
    assert "--opt" in args and "tight" in args and "--hess" in args
    assert "--alpb" in args and "water" in args
    assert "--json" in args
    assert xtb_command_line(_calc(), xyz_name="water.xyz").startswith("xtb water.xyz --gfn 1")


def test_xtb_preview_contains_command_and_xyz():
    preview = xtb_preview_text(_calc(), xyz_name="water.xyz")
    assert "# xTB setup preview" in preview
    assert "# Command:" in preview
    assert "3\nwater" in preview
    assert "O      0.000000" in preview
    assert xyz_text(_calc()).startswith("3\nwater\n")
