from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, GaussianOptions, JobStep, JobType, Program
from molecule_editor.core.models import Atom, Bond, Molecule
from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=False, disable_vtk_render=True)


def _water() -> Molecule:
    return Molecule(
        name="water",
        path="water.xyz",
        atoms=[
            Atom("O", 0.0, 0.0, 0.0),
            Atom("H", 0.0, 0.0, 0.96),
            Atom("H", 0.92, 0.0, -0.28),
        ],
        bonds=[Bond(0, 1, 1), Bond(0, 2, 1)],
    )


def test_builtin_calculation_templates_cover_common_gaussian_workflows() -> None:
    from molecule_editor.core.calculation_templates import built_in_calculation_templates, calculation_input_from_template

    templates = built_in_calculation_templates()
    expected = {
        "gaussian_b3lyp_631gd_opt",
        "gaussian_wb97xd_def2svp_opt_freq",
        "gaussian_tddft",
        "gaussian_nmr",
        "gaussian_irc",
        "gaussian_relaxed_scan",
        "xtb_preopt_gaussian_refine",
    }
    assert expected.issubset(set(templates))

    opt = calculation_input_from_template(templates["gaussian_b3lyp_631gd_opt"], coordinates=(Coordinate("O", 0, 0, 0),))
    assert opt.program == Program.GAUSSIAN
    assert opt.first_step.job_type == JobType.OPTIMIZATION
    assert opt.first_step.gaussian_options.method == "B3LYP"
    assert opt.first_step.gaussian_options.basis == "6-31G(d)"

    opt_freq = calculation_input_from_template(templates["gaussian_wb97xd_def2svp_opt_freq"])
    assert opt_freq.first_step.job_type == JobType.OPT_FREQ
    assert opt_freq.first_step.gaussian_options.method == "wB97X-D"
    assert opt_freq.first_step.gaussian_options.basis == "def2SVP"

    scan = calculation_input_from_template(templates["gaussian_relaxed_scan"])
    assert scan.first_step.job_type == JobType.SCAN
    assert scan.first_step.gaussian_options.modredundant.lines

    workflow = templates["xtb_preopt_gaussian_refine"].workflow_steps
    assert len(workflow) == 2
    assert workflow[0]["program"] == "xTB"
    assert workflow[1]["program"] == "Gaussian"


def test_user_template_and_default_template_roundtrip(tmp_path: Path) -> None:
    from molecule_editor.core.calculation_templates import (
        CalculationTemplateLibrary,
        load_default_template_id,
        load_user_calculation_templates,
        save_default_template_id,
        save_user_calculation_templates,
        template_from_calculation_input,
    )

    calc = CalculationInput(
        program=Program.GAUSSIAN,
        title="template_water",
        charge=0,
        multiplicity=1,
        coordinates=(Coordinate("O", 0, 0, 0),),
        steps=(JobStep(job_type=JobType.OPT_FREQ, gaussian_options=GaussianOptions(method="PBE0", basis="def2-TZVP")),),
    )
    template = template_from_calculation_input(calc, template_id="user_pbe0_opt_freq", name="PBE0 Opt+Freq")
    path = save_user_calculation_templates([template], tmp_path / "templates.json")
    loaded = load_user_calculation_templates(path)
    assert loaded[0].template_id == "user_pbe0_opt_freq"
    assert loaded[0].settings["steps"][0]["gaussian_options"]["method"] == "PBE0"

    default_path = save_default_template_id("user_pbe0_opt_freq", tmp_path / "default_template.json")
    assert load_default_template_id(default_path) == "user_pbe0_opt_freq"

    library = CalculationTemplateLibrary.with_builtin(default_template_id="user_pbe0_opt_freq")
    library.add_user_template(loaded[0])
    assert library.get_default_template().template_id == "user_pbe0_opt_freq"


def test_project_calculation_conditions_roundtrip(tmp_path: Path) -> None:
    from molecule_editor.core.calculation_templates import load_project_calculation_conditions, save_project_calculation_conditions

    calc = CalculationInput(
        program=Program.GAUSSIAN,
        title="project_default",
        steps=(JobStep(job_type=JobType.TD, gaussian_options=GaussianOptions(method="CAM-B3LYP", basis="def2-SVP")),),
    )
    path = save_project_calculation_conditions(calc, tmp_path)
    assert path.name == "calculation_conditions.json"
    loaded = load_project_calculation_conditions(tmp_path)
    assert loaded.settings["steps"][0]["job_type"] == "td"
    assert loaded.settings["steps"][0]["gaussian_options"]["method"] == "CAM-B3LYP"


def test_template_initializes_calculation_setup_dialog(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(_water())
    try:
        assert hasattr(dialog, "template_combo")
        labels = [dialog.template_combo.itemText(i) for i in range(dialog.template_combo.count())]
        assert any("B3LYP/6-31G(d) Opt" in label for label in labels)

        dialog.apply_builtin_template("gaussian_wb97xd_def2svp_opt_freq")
        assert dialog.program_combo.currentText() == "Gaussian"
        assert dialog.job_combo.currentText() == "Opt+Freq"
        assert dialog.gaussian_method_combo.currentText() == "wB97X-D"
        assert dialog.basis_combo.currentText() == "def2SVP"
        assert "wB97X-D/def2SVP" in dialog.input_text_edit.toPlainText()

        dialog.apply_builtin_template("gaussian_tddft")
        assert dialog.job_combo.currentText() == "TD"
        assert dialog.excited_state_check.isChecked()
        assert "TD=(" in dialog.input_text_edit.toPlainText()
    finally:
        dialog.close()
