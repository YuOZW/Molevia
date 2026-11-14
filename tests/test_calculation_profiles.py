from molecule_editor.core.calculation_input import CalculationInput, Coordinate, JobStep, JobType, Program, XtbOptions
from molecule_editor.core.calculation_profiles import load_calculation_profile, profile_from_calculation_input, save_calculation_profile


def test_calculation_profile_json_roundtrip(tmp_path):
    calc = CalculationInput(
        program=Program.XTB,
        title="profile_test",
        charge=1,
        multiplicity=2,
        coordinates=(Coordinate("N", 0, 0, 0),),
        steps=(JobStep(job_type=JobType.ENERGY, xtb_options=XtbOptions(method="GFN0-xTB")),),
    )
    profile = profile_from_calculation_input(calc, name="fast xtb")
    path = save_calculation_profile(profile, tmp_path / "profile.json")
    loaded = load_calculation_profile(path)
    assert loaded.name == "fast xtb"
    assert loaded.program == "xTB"
    assert loaded.charge == 1
    assert loaded.multiplicity == 2
    assert loaded.settings["coordinates"] == []
    assert loaded.settings["steps"][0]["job_type"] == "energy"
    assert loaded.settings["steps"][0]["xtb_options"]["method"] == "GFN0-xTB"
