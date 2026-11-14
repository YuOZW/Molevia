from __future__ import annotations

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, GrrmOptions, JobStep, Program, validate_calculation_input
from molecule_editor.core.calculation_templates import calculation_input_from_template, template_from_calculation_input
from molecule_editor.core.grrm17_input_writer import grrm17_input_text, grrm17_run_command
from molecule_editor.core.grrm17_reader import read_grrm17_input


def _calc(options: GrrmOptions) -> CalculationInput:
    return CalculationInput(
        program=Program.GRRM17,
        title="afir",
        multiplicity=2,
        coordinates=(Coordinate("C", 0.0, 0.0, 0.0), Coordinate("O", 1.2, 0.0, 0.0), Coordinate("H", 0.0, 1.0, 0.0)),
        steps=(JobStep(grrm_options=options),),
    )


def test_sc_afir_writer_keeps_grrm_section_order() -> None:
    calc = _calc(GrrmOptions(gamma=200, target_atoms=(1, 2), sc_find_udc=True, no_bond_rearrange=True, gau_memory_mw=200, gau_processors=2))
    text = grrm17_input_text(calc)
    assert text.startswith("# SC-AFIR/B3LYP/6-31G(d)\n\n0 2\n")
    assert "H      0.000000" in text
    assert "\nOptions\nGauMem=200\nGauProc=2\nAdd Interaction\nTarget=1,2\nGAMMA=200\nEND\nSC=FindUDC\nNoBondRearrange\n" in text
    assert "\n\nOptions" not in text


def test_mc_afir_writer_adds_part_numbers_fragments_and_stopping_rule() -> None:
    calc = _calc(GrrmOptions(job_type="MC-AFIR", gamma=300, mc_part_numbers=(1, 1, 2), mc_fragment_1=(1, 2), mc_fragment_2=(3,), n_fault=50))
    text = grrm17_input_text(calc)
    assert "C      0.000000     0.000000     0.000000 1" in text
    assert "NFault=50\nAdd Interaction\nFragm.1=1,2\nFragm.2=3\n1 2\nGAMMA=300\nEND" in text


def test_conventional_job_can_opt_into_add_interaction() -> None:
    text = grrm17_input_text(_calc(GrrmOptions(
        job_type="MIN", add_interaction_enabled=True, gamma=250,
        mc_fragment_1=(1,), mc_fragment_2=(2,),
    )))
    assert "Add Interaction\nFragm.1=1\nFragm.2=2\n1 2\nGAMMA=250\nEND" in text


def test_add_interaction_supports_multiple_fragments_force_pairs_and_gamma_set() -> None:
    text = grrm17_input_text(_calc(GrrmOptions(
        job_type="MIN", add_interaction_enabled=True, gamma=250, gamma_set=125,
        interaction_fragments=((1,), (2,), (3,)),
        interaction_pairs=("1 2", "1 3 -", "2 3"),
    )))
    assert "Add Interaction\nFragm.1=1\nFragm.2=2\nFragm.3=3\n1 2\n1 3 -\n2 3\nGAMMA=250 set 125\nEND" in text


def test_add_interaction_fields_round_trip_through_grrm_input_reader(tmp_path) -> None:
    source = grrm17_input_text(_calc(GrrmOptions(
        job_type="MIN", add_interaction_enabled=True, gamma=250, gamma_set=125,
        interaction_fragments=((1,), (2,), (3,)), interaction_pairs=("1 2", "1 3 -"),
    )))
    path = tmp_path / "interaction.com"
    path.write_text(source, encoding="utf-8")
    data = read_grrm17_input(str(path)).metadata["grrm17_input"]
    assert data["gamma"] == 250
    assert data["gamma_set"] == 125
    assert data["interaction_fragments"] == ((1,), (2,), (3,))
    assert data["interaction_pairs"] == ("1 2", "1 3 -")


def test_mc_afir_requires_exactly_one_stopping_condition_and_complete_parts() -> None:
    options = GrrmOptions(
        job_type="MC-AFIR", mc_part_numbers=(1, 0, 2),
        interaction_fragments=((1,), (2,)), n_fault=10, n_sample=20,
    )
    codes = validate_calculation_input(_calc(options)).codes()
    assert "grrm.mc.stopping" in codes
    assert "grrm.mc.parts" in codes


def test_grrm_fragments_cannot_share_an_atom() -> None:
    options = GrrmOptions(job_type="MIN", interaction_fragments=((1, 2), (2, 3)))
    assert "grrm.fragment.overlap" in validate_calculation_input(_calc(options)).codes()


def test_ds_afir_requires_matching_reactant_and_writes_it() -> None:
    options = GrrmOptions(job_type="DS-AFIR", reactant_coordinates=(Coordinate("C", 0.1, 0.0, 0.0), Coordinate("O", 1.1, 0.0, 0.0), Coordinate("H", 0.0, 0.9, 0.0)))
    text = grrm17_input_text(_calc(options))
    assert "\nReactant\nC      0.100000" in text
    bad = _calc(GrrmOptions(job_type="DS-AFIR"))
    assert "grrm.ds.reactant_count" in validate_calculation_input(bad).codes()


def test_grrm_options_round_trip_in_template_and_command() -> None:
    calc = _calc(GrrmOptions(target_atoms=(1, 3), extra_options=("Opt = Tight",), external_link="Gaussian"))
    template = template_from_calculation_input(calc, template_id="grrm", name="GRRM")
    restored = calculation_input_from_template(template, coordinates=calc.coordinates)
    assert restored.program == Program.GRRM17
    assert restored.first_step.grrm_options.target_atoms == (1, 3)
    assert "Opt = Tight" in grrm17_input_text(restored)  # user-provided raw input stays verbatim
    assert grrm17_run_command(restored, input_name="afir.com", parallel_runs=4, shutdown_seconds=3600) == "GRRM17p afir -p4 -s3600"


def test_guided_grrm_options_and_coordinate_roles_round_trip(tmp_path) -> None:
    options = GrrmOptions(
        guided_options=(("Opt", "Tight"), ("MaxOPTCYCL", "250"), ("DownDC", "12")),
        external_atoms=(1,), frozen_atoms=(2,),
    )
    source = grrm17_input_text(_calc(options))
    assert "External Atoms\nC" in source
    assert "Frozen Atoms\nO" in source
    assert "Opt=Tight" in source
    assert "MaxOPTCYCL=250" in source
    assert "DownDC" in source
    path = tmp_path / "guided.com"
    path.write_text(source, encoding="utf-8")
    data = read_grrm17_input(str(path)).metadata["grrm17_input"]
    # GRRM's role headings move the corresponding coordinates after reaction
    # center atoms, so the parsed indices are the actual generated order.
    assert data["external_atoms"] == (2,)
    assert data["frozen_atoms"] == (3,)
    assert ("Opt", "Tight") in data["guided_options"]
    assert ("DownDC", "12") in data["guided_options"]


def test_product_block_and_sc_afir10_are_written_and_read(tmp_path) -> None:
    calc = _calc(GrrmOptions(
        job_type="SC-AFIR10",
        product_coordinates=(Coordinate("C", 0.2, 0.0, 0.0), Coordinate("O", 1.2, 0.0, 0.0), Coordinate("H", 0.0, 1.2, 0.0)),
    ))
    source = grrm17_input_text(calc)
    assert "# SC-AFIR10/" in source
    assert "Product\nC      0.200000" in source
    path = tmp_path / "product.com"
    path.write_text(source, encoding="utf-8")
    data = read_grrm17_input(str(path)).metadata["grrm17_input"]
    assert data["job_type"] == "SC-AFIR10"
    assert data["product_coordinates"][0][0] == "C"
