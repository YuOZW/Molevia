from __future__ import annotations

from dataclasses import replace

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, GaussianOptions, JobStep, JobType, Link0Options, Program
from molecule_editor.core.gaussian_input_writer import gaussian_input_text
from molecule_editor.core.gaussian_keyword_dictionary import analyze_route_keywords, keyword_tooltip_text, lookup_keyword
from molecule_editor.core.gaussian_link1 import GaussianLink1Plan, GaussianLink1StepDraft, build_link1_calculation, default_link1_plan
from molecule_editor.core.gaussian_postprocess import GaussianPostprocessOptions, append_postprocess_to_submit_script, build_gaussian_postprocess_plan
from molecule_editor.core.gaussian_route_builder import build_gaussian_route, default_route_templates, step_from_template
from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType
from molecule_editor.core.remote_workflows import build_remote_job_package


def water_calc() -> CalculationInput:
    coords = (
        Coordinate("O", 0.0, 0.0, 0.0),
        Coordinate("H", 0.0, 0.0, 0.96),
        Coordinate("H", 0.0, 0.75, -0.24),
    )
    return CalculationInput(program=Program.GAUSSIAN, title="water", coordinates=coords)


def remote_profile() -> RemoteProfile:
    return RemoteProfile(
        name="test",
        host="cluster.example.org",
        scheduler=SchedulerType.SHELL,
        program_commands={"gaussian": "g16 < {input} > {log}"},
        formchk_command="formchk {chk} {fchk}",
        cubegen_command="cubegen 0 {request} {fchk} {cube} {grid}",
    )


def test_route_builder_templates_and_dictionary() -> None:
    templates = default_route_templates()
    assert {t.template_id for t in templates} >= {"opt_freq_smd", "td_after_opt", "nmr"}
    result = build_gaussian_route(templates[0].job_type, templates[0].options)
    assert result.route_text.startswith("#p")
    assert "Opt" in result.route_text and "Freq" in result.route_text
    assert lookup_keyword("Opt=(CalcFC)") is not None
    assert "構造最適化" in keyword_tooltip_text("Opt")
    issues = analyze_route_keywords(["B3LYP/6-31G(d)", "Geom=Check"])
    assert any(issue.code == "gaussian.geom.guess" for issue in issues)


def test_link1_plan_generates_multiple_gaussian_steps_and_omits_geom_check_coordinates() -> None:
    calc = water_calc()
    plan = GaussianLink1Plan(
        (
            GaussianLink1StepDraft(JobType.OPTIMIZATION, "opt", chk="water.chk"),
            GaussianLink1StepDraft(JobType.FREQUENCY, "freq", chk="water.chk", oldchk="water.chk", use_geom_check=True, use_guess_read=True),
        )
    )
    linked = build_link1_calculation(calc, plan)
    assert len(linked.steps) == 2
    text = gaussian_input_text(linked)
    assert "--Link1--" in text
    assert "%oldchk=water.chk" in text
    assert "Geom=Check" in text and "Guess=Read" in text
    second = text.split("--Link1--", 1)[1]
    assert "O      0.000000" not in second


def test_postprocess_plan_and_remote_package_append_commands() -> None:
    calc = water_calc()
    first = calc.first_step
    g = replace(
        first.gaussian_options,
        link0=Link0Options(chk="water.chk"),
        postprocess_formchk=True,
        postprocess_cube_requests=("Density=SCF", "Potential=SCF"),
        postprocess_mo_indices=(5,),
    )
    calc = calc.with_first_step(replace(first, gaussian_options=g))
    profile = remote_profile()
    package = build_remote_job_package(calc, profile)
    assert "formchk" in package.submit_script_text
    assert "Density=SCF" in package.submit_script_text
    assert "Potential=SCF" in package.submit_script_text
    assert "MO=5" in package.submit_script_text
    plan = build_gaussian_postprocess_plan(calc, profile, GaussianPostprocessOptions(True, ("Density=SCF",), (5,)))
    assert "water.fchk" in plan.expected_files
    assert "water_MO5.cube" in plan.expected_files


def test_remote_profile_postprocess_commands_roundtrip() -> None:
    profile = remote_profile()
    restored = RemoteProfile.from_dict(profile.to_dict())
    assert restored.formchk_command == profile.formchk_command
    assert restored.cubegen_command == profile.cubegen_command
