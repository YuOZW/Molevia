from pathlib import Path

import pytest

from molecule_editor.core.calculation_input import (
    CalculationInput,
    Coordinate,
    JobStep,
    JobType,
    Program,
)
from molecule_editor.core.calculation_input_import import (
    SETUP_METADATA_KEY,
    calculation_input_import_from_molecule,
)
from molecule_editor.core.gaussian_input_writer import gaussian_input_text
from molecule_editor.core.gaussian_link1 import (
    GaussianLink1Plan,
    GaussianLink1StepDraft,
    build_link1_calculation,
)
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.grrm17_input_writer import grrm17_input_text
from molecule_editor.core.grrm17_reader import read_grrm17_input
from molecule_editor.io.file_dispatcher import read_molecules_for_path
from tests.fixtures.grrm.fixtures import write_repath_log


GRRM_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "grrm"


@pytest.fixture(scope="module")
def qt_app():
    from tests.qt_test_utils import make_qt_app

    yield make_qt_app(require_vtk=False, disable_vtk_render=True)


def test_gaussian_input_load_attaches_editable_setup_settings(tmp_path: Path) -> None:
    path = tmp_path / "water.gjf"
    path.write_text(
        "%chk=water.chk\n%nprocshared=8\n%mem=16GB\n#p B3LYP/6-31G(d) Opt Freq\n\nwater title\n\n0 1\nO 0 0 0\nH 0 0 1\nH 1 0 0\n\n",
        encoding="utf-8",
    )

    molecule = read_molecules_for_path(path)[0]
    imported = calculation_input_import_from_molecule(molecule)

    assert SETUP_METADATA_KEY in molecule.metadata
    assert imported is not None
    assert imported.fidelity == "exact"
    assert imported.calculation_input.program == Program.GAUSSIAN
    assert imported.calculation_input.charge == 0
    assert imported.calculation_input.first_step.gaussian_options.link0.nprocshared == 8
    assert imported.calculation_input.first_step.gaussian_options.link0.memory_gb == 16


def test_gaussian_input_opt_freq_import_does_not_duplicate_job_keywords(tmp_path: Path) -> None:
    path = tmp_path / "water_opt_freq.gjf"
    path.write_text(
        "#p B3LYP/6-31G(d) Opt Freq\n\nwater\n\n0 1\nO 0 0 0\nH 0 0 1\nH 1 0 0\n\n",
        encoding="utf-8",
    )
    molecule = read_molecules_for_path(path)[0]
    imported = calculation_input_import_from_molecule(molecule)
    assert imported is not None

    route = next(line for line in gaussian_input_text(imported.calculation_input).splitlines() if line.startswith("#"))

    assert route.casefold().count("opt") == 1
    assert route.casefold().count("freq") == 1


@pytest.mark.parametrize(
    ("job_token", "expected_token"),
    (("SP", " SP"), ("TD", "TD="), ("NMR", " NMR"), ("IRC", "IRC=(")),
)
def test_gaussian_input_single_job_keyword_is_not_duplicated(tmp_path: Path, job_token: str, expected_token: str) -> None:
    path = tmp_path / f"water_{job_token.lower()}.gjf"
    path.write_text(
        f"#p HF/3-21G {job_token}\n\nwater\n\n0 1\nO 0 0 0\nH 0 0 1\nH 1 0 0\n\n",
        encoding="utf-8",
    )
    imported = calculation_input_import_from_molecule(read_molecules_for_path(path)[0])
    assert imported is not None

    route = next(line for line in gaussian_input_text(imported.calculation_input).splitlines() if line.startswith("#"))

    assert route.upper().count(expected_token.upper()) == 1


def test_gaussian_input_link1_stages_are_all_imported_and_regenerated(tmp_path: Path) -> None:
    base = CalculationInput(
        program=Program.GAUSSIAN,
        title="water_link1",
        coordinates=(Coordinate("O", 0, 0, 0), Coordinate("H", 0, 0, 1), Coordinate("H", 1, 0, 0)),
        steps=(JobStep(job_type=JobType.OPTIMIZATION),),
    )
    linked = build_link1_calculation(
        base,
        GaussianLink1Plan((
            GaussianLink1StepDraft(JobType.OPTIMIZATION, "opt", chk="water.chk"),
            GaussianLink1StepDraft(JobType.FREQUENCY, "freq", chk="water.chk", oldchk="water.chk", use_geom_check=True, use_guess_read=True),
        )),
    )
    path = tmp_path / "water_link1.gjf"
    path.write_text(gaussian_input_text(linked), encoding="utf-8")

    molecule = read_molecules_for_path(path)[0]
    imported = calculation_input_import_from_molecule(molecule)
    assert imported is not None
    assert [step.job_type for step in imported.calculation_input.steps] == [JobType.OPTIMIZATION, JobType.FREQUENCY]

    regenerated = gaussian_input_text(imported.calculation_input)
    assert regenerated.count("--Link1--") == 1
    assert "Geom=Check" in regenerated and "Guess=Read" in regenerated


def test_grrm_input_load_attaches_setup_settings() -> None:
    molecule = read_molecules_for_path(GRRM_FIXTURES / "repath.com")[0]
    imported = calculation_input_import_from_molecule(molecule)

    assert imported is not None
    assert imported.calculation_input.program == Program.GRRM17
    assert imported.calculation_input.first_step.grrm_options.job_type == "REPATH"
    assert imported.calculation_input.first_step.grrm_options.infile == "SC_xTB2"
    assert len(imported.calculation_input.coordinates) == len(molecule.atoms)


def test_grrm_result_uses_selected_record_coordinates_for_partial_setup(tmp_path: Path) -> None:
    records = read_molecules_for_path(write_repath_log(tmp_path))
    selected = next(record for record in records if record.metadata["grrm17"]["label"] == "EQ 11")

    imported = calculation_input_import_from_molecule(selected)

    assert imported is not None
    assert imported.source_kind == "result"
    assert imported.fidelity == "partial"
    assert len(imported.calculation_input.coordinates) == 24
    assert all(coordinate.z == 1.0 for coordinate in imported.calculation_input.coordinates)


def test_gaussian_log_metadata_recreates_partial_setup() -> None:
    molecule = Molecule(
        "completed", "completed.log", [Atom("H", 0, 0, 0)], source_format="gaussian_log",
        metadata={"route_text": "#p M06-2X/def2-SVP Opt", "charge_multiplicity": "Charge = -1 Multiplicity = 2"},
    )

    imported = calculation_input_import_from_molecule(molecule)

    assert imported is not None
    assert imported.fidelity == "partial"
    assert imported.calculation_input.charge == -1
    assert imported.calculation_input.multiplicity == 2
    assert imported.calculation_input.first_step.gaussian_options.method == "M06-2X"


def test_setup_dialog_applies_imported_grrm_input(qt_app) -> None:  # noqa: ANN001
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    molecule = read_molecules_for_path(GRRM_FIXTURES / "repath.com")[0]
    imported = calculation_input_import_from_molecule(molecule)
    dialog = CalculationSetupDialog(molecule)
    dialog.apply_calculation_import(imported)

    assert dialog.program_combo.currentText() == "GRRM17"
    assert dialog.job_combo.currentText() == "RePATH"
    assert dialog.grrm_infile_edit.text() == "SC_xTB2"
    assert dialog.import_notice_label.isHidden() is False
    dialog.close()


def test_all_grrm_fixture_inputs_preserve_calculation_conditions(tmp_path: Path) -> None:
    """Every supplied GRRM input must survive setup import/export unchanged."""

    input_paths = sorted(GRRM_FIXTURES.glob("*.com"))
    assert input_paths
    for source in input_paths:
        molecule = read_molecules_for_path(source)[0]
        imported = calculation_input_import_from_molecule(molecule)
        assert imported is not None, source
        output = tmp_path / source.name
        output.write_text(grrm17_input_text(imported.calculation_input), encoding="utf-8")
        original = read_grrm17_input(str(source)).metadata["grrm17_input"]
        regenerated = read_grrm17_input(str(output)).metadata["grrm17_input"]
        for key in ("job_type", "route_text", "infile", "external_link", "verbatim_options"):
            assert regenerated[key] == original[key], f"{source}: {key}"


def test_lup_input_restores_lup_and_numeric_downdc(qt_app) -> None:  # noqa: ANN001
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    source = GRRM_FIXTURES / "lup.com"
    molecule = read_molecules_for_path(source)[0]
    imported = calculation_input_import_from_molecule(molecule)
    assert imported is not None
    assert imported.calculation_input.first_step.grrm_options.job_type == "LUP"
    assert ("DownDC", "12") in imported.calculation_input.first_step.grrm_options.guided_options
    dialog = CalculationSetupDialog(molecule)
    try:
        dialog.apply_calculation_import(imported)
        assert dialog.job_combo.currentText() == "LUP"
        values = {
            dialog.grrm_option_table.item(row, 1).data(256): dialog.grrm_option_table.item(row, 2).text()
            for row in range(dialog.grrm_option_table.rowCount())
        }
        assert values["DownDC"] == "12"
    finally:
        dialog.close()


def test_editing_loaded_grrm_option_refreshes_preview(qt_app) -> None:  # noqa: ANN001
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    source = GRRM_FIXTURES / "lup.com"
    molecule = read_molecules_for_path(source)[0]
    imported = calculation_input_import_from_molecule(molecule)
    assert imported is not None
    dialog = CalculationSetupDialog(molecule)
    try:
        dialog.apply_calculation_import(imported)
        row = next(row for row in range(dialog.grrm_option_table.rowCount()) if dialog.grrm_option_table.item(row, 1).data(256) == "DownDC")
        dialog.grrm_option_table.item(row, 2).setText("18")
        dialog.update_input_text()
        assert "DownDC=18" in dialog.input_text_edit.toPlainText()
        assert "DownDC=12" not in dialog.input_text_edit.toPlainText()
    finally:
        dialog.close()


def test_setup_dialog_regenerates_every_grrm_fixture_input_condition(qt_app, tmp_path: Path) -> None:  # noqa: ANN001
    """The actual setup dialog must retain each supplied GRRM input condition."""
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    input_paths = sorted(GRRM_FIXTURES.glob("*.com"))
    assert input_paths
    for source in input_paths:
        molecule = read_molecules_for_path(source)[0]
        imported = calculation_input_import_from_molecule(molecule)
        assert imported is not None
        dialog = CalculationSetupDialog(molecule)
        try:
            dialog.apply_calculation_import(imported)
            generated = tmp_path / source.name
            generated.write_text(grrm17_input_text(dialog._current_calculation_input()), encoding="utf-8")
        finally:
            dialog.close()
        original = read_grrm17_input(str(source)).metadata["grrm17_input"]
        regenerated = read_grrm17_input(str(generated)).metadata["grrm17_input"]
        for key in ("job_type", "route_text", "infile", "external_link", "verbatim_options"):
            assert regenerated[key] == original[key], f"{source}: {key}"
