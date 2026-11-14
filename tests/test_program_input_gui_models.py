from molecule_editor.gui.calculation_setup.program_selector import official_program_tab_specs, supported_program_display_names, program_id_from_display_name


def test_program_input_gui_specs_include_official_programs() -> None:
    names = supported_program_display_names()
    assert {"Gaussian", "GRRM17", "xTB", "PSI4", "LAMMPS"}.issubset(set(names))
    specs = {spec.program_id: spec for spec in official_program_tab_specs()}
    assert specs["gaussian"].can_run_remote is True
    assert specs["psi4"].input_writer_id == "psi4_input_writer"
    assert specs["grrm17"].can_run_local is False
    assert specs["lammps"].can_run_local is True
    assert program_id_from_display_name("PSI4") == "psi4"
