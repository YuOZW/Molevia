from __future__ import annotations

import pytest

from molecule_editor.core.calculation_input import GaussianOptions, JobType, TDOptions
from molecule_editor.core.gaussian_keywords import route_section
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


def test_gaussian_route_supports_v1_job_types() -> None:
    td_options = GaussianOptions(td=TDOptions(enabled=True, nstates=12, root=2, spin="Singlets"))
    assert "TD=(NStates=12,Root=2,Singlets)" in route_section(JobType.TD, td_options)
    assert route_section(JobType.NMR, GaussianOptions()).endswith("NMR")
    assert "Opt=ModRedundant" in route_section(JobType.SCAN, GaussianOptions())


def test_dialog_exposes_gaussian_input_setup_v1_controls(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(_water())
    try:
        dialog.program_combo.setCurrentText("Gaussian")
        qt_app.processEvents()

        labels = [dialog.job_combo.itemText(i) for i in range(dialog.job_combo.count())]
        assert labels == ["SP", "Opt", "Freq", "Opt+Freq", "TD", "NMR", "IRC", "Scan"]
        assert dialog.gaussian_method_combo.isEditable()
        assert dialog.basis_combo.isEditable()
        assert not hasattr(dialog, "route_preview_edit")
        assert dialog.input_text_edit.objectName() == "gaussian_input_preview"
        assert dialog.validation_summary_edit.objectName() == "gaussian_validation_summary"
    finally:
        dialog.close()


def test_dialog_generates_opt_and_opt_freq_inputs(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(_water())
    try:
        dialog.program_combo.setCurrentText("Gaussian")
        dialog.gaussian_method_combo.setCurrentText("wB97X-D")
        dialog.basis_combo.setCurrentText("def2-SVP")
        dialog.charge_spin.setValue(0)
        dialog.multiplicity_spin.setValue(1)
        dialog.chk_name_edit.setText("water_opt")
        dialog.nproc_spin.setValue(8)
        dialog.memory_spin.setValue(16)

        dialog.job_combo.setCurrentText("Opt")
        dialog.update_input_text()
        opt_text = dialog.input_text_edit.toPlainText()
        assert "%chk=water_opt.chk" in opt_text
        assert "%nprocshared=8" in opt_text
        assert "%mem=16GB" in opt_text
        assert "#p wB97X-D/def2-SVP Opt" in opt_text
        assert "0 1" in opt_text

        dialog.job_combo.setCurrentText("Opt+Freq")
        dialog.update_input_text()
        opt_freq_text = dialog.input_text_edit.toPlainText()
        assert "Opt" in opt_freq_text and "Freq" in opt_freq_text
    finally:
        dialog.close()


def test_dialog_generates_td_nmr_and_scan_inputs(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(_water())
    try:
        dialog.program_combo.setCurrentText("Gaussian")
        dialog.gaussian_method_combo.setCurrentText("B3LYP")
        dialog.basis_combo.setCurrentText("6-31G(d)")

        dialog.job_combo.setCurrentText("TD")
        dialog.td_nstates_spin.setValue(12)
        dialog.td_root_spin.setValue(2)
        dialog.td_spin_combo.setCurrentText("Singlets")
        dialog.update_input_text()
        td_text = dialog.input_text_edit.toPlainText()
        assert "TD=(NStates=12,Root=2,Singlets)" in td_text

        dialog.job_combo.setCurrentText("NMR")
        dialog.update_input_text()
        assert " NMR" in dialog.input_text_edit.toPlainText()

        dialog.job_combo.setCurrentText("Scan")
        dialog.scan_modredundant_edit.setPlainText("B 1 2 S 10 0.05")
        dialog.update_input_text()
        scan_text = dialog.input_text_edit.toPlainText()
        assert "Opt=(ModRedundant)" in scan_text or "Opt=ModRedundant" in scan_text
        assert "B 1 2 S 10 0.05" in scan_text
    finally:
        dialog.close()
