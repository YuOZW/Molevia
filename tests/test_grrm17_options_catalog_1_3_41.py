from __future__ import annotations

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, GrrmOptions, JobStep, Program
from molecule_editor.core.grrm17_input_writer import grrm17_input_text
from molecule_editor.core.grrm17_options import GRRM17_OPTION_CATALOG, grrm17_option_spec, grrm17_option_specs_for_job


def test_manual_option_catalog_covers_guided_single_line_options() -> None:
    # Block grammars are offered as raw-text templates in the GUI; this test
    # covers the single-line options that can be typed and validated directly.
    expected = {
        "Derivative", "DownInitSize", "DS-BETA", "EigenCheck", "HESLOW",
        "KeepIntFiles", "LUP=SingleSTEP", "MaxLUPITR", "MicroIt", "ModelF",
        "OptX", "RandBox-X", "Read Part-n", "RTemperature", "SaddleFC",
        "SC=InterOnly", "SCGO_nLowest", "SkipIRC", "SPHIGH", "Temperature", "UpFC",
    }
    assert len(GRRM17_OPTION_CATALOG) >= 90
    assert all(grrm17_option_spec(keyword) is not None for keyword in expected)
    assert grrm17_option_spec("DS-BETA").supports("DS-AFIR")  # type: ignore[union-attr]
    assert grrm17_option_spec("DS-BETA").supports("SC-AFIR") is False  # type: ignore[union-attr]
    assert grrm17_option_spec("LUP=SingleSTEP") in grrm17_option_specs_for_job("LUP")


def test_guided_manual_options_generate_grrm_syntax() -> None:
    calc = CalculationInput(
        program=Program.GRRM17,
        coordinates=(Coordinate("H", 0, 0, 0),),
        multiplicity=2,
        steps=(JobStep(grrm_options=GrrmOptions(job_type="LUP", guided_options=(("DownDC", "12"), ("LUP=SingleSTEP", ""), ("MaxLUPITR", "8"), ("Stable", "Opt")))),),
    )
    text = grrm17_input_text(calc)
    assert "DownDC=12" in text
    assert "LUP=SingleSTEP" in text
    assert "MaxLUPITR=8" in text
    assert "Stable=Opt" in text


def test_sc_afir2_uses_sc_catalog_and_special_syntax() -> None:
    assert grrm17_option_spec("SC=PathPara").supports("SC-AFIR2")  # type: ignore[union-attr]
    calc = CalculationInput(
        program=Program.GRRM17,
        coordinates=(Coordinate("H", 0, 0, 0),),
        multiplicity=2,
        steps=(JobStep(grrm_options=GrrmOptions(job_type="SC-AFIR2", guided_options=(("SC=PathPara", "-1/2"), ("NoBondRearrange", "0.1")))),),
    )
    text = grrm17_input_text(calc)
    assert "SC=PathPara-1/2" in text
    assert "NoBondRearrange=0.1" in text
