from __future__ import annotations

from molecule_editor.core.program_capabilities import ProgramSupportLevel
from molecule_editor.core.program_registry import (
    OFFICIAL_PROGRAM_IDS,
    get_program,
    official_programs,
    maintenance_programs,
    normalize_program_id,
    not_planned_programs,
    official_program_file_filter,
    program_for_path,
    support_matrix_rows,
)


def test_official_programs_match_revised_policy() -> None:
    ids = tuple(program.program_id for program in official_programs())
    assert ids == OFFICIAL_PROGRAM_IDS
    assert ids == ("gaussian", "grrm17", "xtb", "psi4", "lammps")
    assert get_program("Gaussian").can_run_remote is True
    assert get_program("Gaussian").can_run_local is False
    assert get_program("xTB").can_write_input is True
    assert get_program("PSI4").can_read_results is True
    assert get_program("LAMMPS").supports_trajectory is True


def test_legacy_and_not_planned_programs_are_explicit() -> None:
    maintenance = {program.program_id for program in maintenance_programs()}
    assert {"orca", "qchem", "cp2k"}.issubset(maintenance)
    assert get_program("Molden").support_level == ProgramSupportLevel.INTERCHANGE
    assert get_program("Q-Chem").can_read_results is True
    assert get_program("CP2K").supports_periodic is True
    not_planned = {program.program_id for program in not_planned_programs()}
    for pid in ("molpro", "adf", "ams", "turbomole", "vasp", "wfn", "wfx"):
        assert pid in not_planned
        assert get_program(pid).can_write_input is False
        assert get_program(pid).can_read_results is False


def test_program_alias_normalization() -> None:
    assert normalize_program_id("g16") == "gaussian"
    assert normalize_program_id("GFN2-xTB") == "xtb"
    assert normalize_program_id("Q-Chem") == "qchem"
    assert normalize_program_id("orca_output") == "orca"


def test_program_registry_support_matrix_is_serializable() -> None:
    rows = support_matrix_rows()
    by_id = {row["program_id"]: row for row in rows}
    assert by_id["gaussian"]["support_level"] == "official"
    assert by_id["orca"]["maintenance_only"] is True
    assert by_id["vasp"]["not_planned"] is True
    assert ".gjf" in by_id["gaussian"]["input_extensions"]
    assert ".lammpstrj" in by_id["lammps"]["output_extensions"]


def test_program_for_path_reports_registered_candidates() -> None:
    assert get_program("gaussian") in program_for_path("molecule.gjf")
    assert get_program("lammps") in program_for_path("traj.lammpstrj")
    # .out is intentionally ambiguous and can match official future readers and
    # the retained maintenance-only ORCA reader.
    candidates = {program.program_id for program in program_for_path("result.out")}
    assert {"gaussian", "psi4", "orca", "qchem", "cp2k"}.issubset(candidates)


def test_official_program_file_filter_contains_formal_targets() -> None:
    text = official_program_file_filter()
    for label in ("Gaussian", "GRRM17", "xTB", "PSI4", "LAMMPS"):
        assert label in text
    assert "ORCA" not in text
    assert "*.lammpstrj" in text
