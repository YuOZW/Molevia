from __future__ import annotations

import pytest
from PySide6 import QtWidgets

from molecule_editor.core.models import Atom, Molecule
from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=False, disable_vtk_render=True)


def test_grrm17_setup_generates_sc_afir_preview(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0), Atom("H", 0, 0, 1), Atom("H", 1, 0, 0)]))
    try:
        dialog.program_combo.setCurrentText("GRRM17")
        dialog.job_combo.setCurrentText("SC-AFIR")
        dialog.grrm_gamma_spin.setValue(200)
        dialog.grrm_target_edit.setText("1,2")
        dialog.grrm_gaumem_check.setChecked(True)
        dialog.grrm_gaumem_spin.setValue(200)
        dialog.update_input_text()
        text = dialog.input_text_edit.toPlainText()
        assert "# SC-AFIR/B3LYP/6-31G(d)" in text
        assert "Target=1,2" in text
        assert "GauMem=200" in text
        assert "実行コマンド例" not in text
        assert not dialog.grrm_job_box.isHidden()
        assert not dialog.run_button.isEnabled()
        assert not dialog.remote_submit_button.isEnabled()
    finally:
        dialog.close()


def test_grrm17_guided_option_editor_adds_job_specific_option(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0)]))
    try:
        dialog.program_combo.setCurrentText("GRRM17")
        dialog.job_combo.setCurrentText("RePATH")
        assert dialog.grrm_option_keyword_combo.findData("PTOnly") >= 0
        dialog.grrm_option_keyword_combo.setCurrentIndex(dialog.grrm_option_keyword_combo.findData("PTOnly"))
        dialog.grrm_option_add_button.click()
        assert dialog.grrm_option_table.rowCount() == 1
        dialog.update_input_text()
        assert "PTOnly" in dialog.input_text_edit.toPlainText()
    finally:
        dialog.close()


def test_grrm17_job_selector_has_guided_subset_and_allows_manual_job(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0)]))
    try:
        dialog.program_combo.setCurrentText("GRRM17")
        assert [dialog.job_combo.itemText(index) for index in range(dialog.job_combo.count())] == dialog.GRRM17_JOB_TYPES
        assert dialog.job_combo.isEditable()
        dialog.job_combo.setCurrentText("CUSTOM-GRRM")
        assert dialog.job_combo.currentText() == "CUSTOM-GRRM"
        dialog.grrm_block_template_combo.setCurrentText("Bond Condition … END")
        dialog.grrm_block_template_button.click()
        assert "Bond Condition\n1 2 plus\nEND" in dialog.grrm_extra_options_edit.toPlainText()
    finally:
        dialog.close()


def test_grrm17_job_change_switches_required_inputs_and_option_availability(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0)]))
    try:
        dialog.program_combo.setCurrentText("GRRM17")
        assert dialog.findChild(QtWidgets.QScrollArea, "calculation_setup_scroll_area") is not None
        assert dialog.height() * 3 <= dialog.width() * 2 + 3

        dialog.job_combo.setCurrentText("MC-AFIR")
        assert not dialog.grrm_parts_table.isHidden()
        assert dialog.grrm_option_keyword_combo.findData("PTOnly") == -1

        dialog.job_combo.setCurrentText("DS-AFIR")
        assert not dialog.grrm_reactant_edit.isHidden()
        assert dialog.grrm_option_keyword_combo.findData("DS-BETA") >= 0

        dialog.job_combo.setCurrentText("RePATH")
        assert not dialog.grrm_infile_edit.isHidden()
        assert dialog.grrm_option_keyword_combo.findData("PTOnly") >= 0
        assert dialog.grrm_option_keyword_combo.findData("DS-BETA") == -1
    finally:
        dialog.close()


def test_input_text_tab_is_preview_only_and_td_auto_check_resets(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0)]))
    try:
        assert all(button.text() != "再生成" for button in dialog.findChildren(QtWidgets.QPushButton))
        assert dialog.findChild(QtWidgets.QPlainTextEdit, "gaussian_route_preview") is None

        dialog.program_combo.setCurrentText("Gaussian")
        dialog.job_combo.setCurrentText("TD")
        assert dialog.excited_state_check.isChecked()
        dialog.job_combo.setCurrentText("Opt")
        assert not dialog.excited_state_check.isChecked()

        dialog.excited_state_check.setChecked(True)
        dialog.job_combo.setCurrentText("TD")
        dialog.job_combo.setCurrentText("Freq")
        assert dialog.excited_state_check.isChecked()
    finally:
        dialog.close()


def test_grrm_add_interaction_box_is_optional_for_min_and_required_for_sc(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0), Atom("H", 0, 0, 1)]))
    try:
        dialog.program_combo.setCurrentText("GRRM17")
        dialog.job_combo.setCurrentText("MIN")
        assert dialog.grrm_fragment_1_edit.isHidden()
        assert dialog.grrm_fragment_2_edit.isHidden()
        assert not dialog.grrm_add_interaction_check.isChecked()
        assert dialog.grrm_add_interaction_check.isEnabled()
        assert not dialog.grrm_gamma_set_spin.isEnabled()
        assert dialog.grrm_gamma_set_spin.suffix() == " kJ/mol"
        dialog.grrm_gamma_set_check.setChecked(True)
        assert dialog.grrm_gamma_set_spin.isEnabled()
        dialog.grrm_gamma_set_check.setChecked(False)
        dialog.grrm_add_interaction_check.setChecked(True)
        dialog.grrm_fragment_1_edit.setText("1")
        dialog.grrm_fragment_2_edit.setText("2")
        dialog.grrm_gamma_spin.setValue(250)
        assert "Add Interaction\nFragm.1=1\nFragm.2=2\n1 2\nGAMMA=250\nEND" in dialog.input_text_edit.toPlainText()

        dialog.job_combo.setCurrentText("SC-AFIR")
        assert dialog.grrm_add_interaction_check.isChecked()
        assert not dialog.grrm_add_interaction_check.isEnabled()
    finally:
        dialog.close()


def test_grrm_fragment_buttons_add_and_remove_rows_without_signal_arguments(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0), Atom("H", 0, 0, 1)]))
    try:
        dialog.program_combo.setCurrentText("GRRM17")
        assert dialog.grrm_fragments_table.rowCount() == 2
        dialog.grrm_add_fragment_button.click()
        assert dialog.grrm_fragments_table.rowCount() == 3
        dialog.grrm_fragments_table.setCurrentCell(1, 0)
        dialog.grrm_remove_fragment_button.click()
        assert dialog.grrm_fragments_table.rowCount() == 2
        assert [dialog.grrm_fragments_table.item(row, 0).text() for row in range(2)] == ["Fragm.1", "Fragm.2"]
        dialog.grrm_fragments_table.setCurrentCell(0, 0)
        dialog.grrm_remove_fragment_button.click()
        assert dialog.grrm_fragments_table.rowCount() == 2
    finally:
        dialog.close()


def test_grrm_part_one_is_populated_when_a_molecule_is_set_after_dialog_creation(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog()
    try:
        dialog.set_molecule(Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0), Atom("H", 0, 0, 1), Atom("H", 1, 0, 0)]))
        assert dialog._grrm_part_edit(0).text() == "1-3"
    finally:
        dialog.close()


def test_mc_afir_fragment_and_part_edits_refresh_input_preview_immediately(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0), Atom("H", 0, 0, 1), Atom("H", 1, 0, 0)]))
    try:
        dialog.program_combo.setCurrentText("GRRM17")
        dialog.job_combo.setCurrentText("MC-AFIR")
        dialog._grrm_fragment_edit(0).setText("1")
        dialog._grrm_fragment_edit(0).editingFinished.emit()
        dialog._grrm_fragment_edit(1).setText("2,3")
        dialog._grrm_fragment_edit(1).editingFinished.emit()
        dialog._grrm_part_edit(1).setText("1")
        dialog._grrm_part_edit(1).editingFinished.emit()
        preview = dialog.input_text_edit.toPlainText()
        assert "O      0.000000     0.000000     0.000000 2" in preview
        assert "H      0.000000     0.000000     1.000000 1" in preview
        assert "Fragm.1=1" in preview
        assert "Fragm.2=2,3" in preview
    finally:
        dialog.close()


def test_grrm_add_interaction_uses_selected_atoms_and_mc_requires_one_stop_choice(qt_app) -> None:
    from types import SimpleNamespace
    from PySide6 import QtWidgets
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    parent = QtWidgets.QWidget()
    parent.view = SimpleNamespace(selected_atoms=[0, 2])
    dialog = CalculationSetupDialog(
        Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0), Atom("H", 0, 0, 1), Atom("H", 1, 0, 0)]),
        parent=parent,
    )
    try:
        dialog.program_combo.setCurrentText("GRRM17")
        dialog.job_combo.setCurrentText("SC-AFIR")
        dialog._set_grrm_line_edit_from_selection(dialog.grrm_target_edit)
        assert dialog.grrm_target_edit.text() == "1,3"

        dialog.job_combo.setCurrentText("MIN")
        dialog.grrm_add_interaction_check.setChecked(True)
        cell = dialog.grrm_fragments_table.cellWidget(0, 1)
        dialog._set_grrm_line_edit_from_selection(cell.findChild(QtWidgets.QLineEdit))
        assert "Fragm.1=1,3" in dialog.input_text_edit.toPlainText()

        fragment_two = dialog.grrm_fragments_table.cellWidget(1, 1)
        next(button for button in fragment_two.findChildren(QtWidgets.QPushButton) if button.text() == "選択原子を反映").click()
        assert dialog._grrm_fragment_edit(0).text() == ""
        assert dialog._grrm_fragment_edit(1).text() == "1,3"

        dialog.job_combo.setCurrentText("MC-AFIR")
        assert dialog._grrm_part_edit(0).text() == "1-3"
        part_cell = dialog.grrm_parts_table.cellWidget(1, 1)
        next(button for button in part_cell.findChildren(QtWidgets.QPushButton) if button.text() == "選択原子を反映").click()
        assert dialog._grrm_part_numbers() == (2, 1, 2)
        assert dialog._grrm_part_edit(0).text() == "2"
        assert dialog._grrm_part_edit(1).text() == "1,3"
        assert dialog._format_grrm_atom_numbers((1, 2, 3, 6, 8, 9)) == "1-3,6,8-9"
        dialog._assign_grrm_fragment_atoms(0, (1,))
        dialog._assign_grrm_fragment_atoms(1, (2, 3))
        preview = dialog.input_text_edit.toPlainText()
        assert "Fragm.1=1" in preview
        assert "Fragm.2=2,3" in preview
        assert "O      0.000000     0.000000     0.000000 2" in preview
        dialog._highlight_grrm_atoms((1, 3))
        assert parent.view.selected_atoms == [0, 2]
        dialog.grrm_nsample_check.setChecked(True)
        assert not dialog.grrm_nfault_check.isChecked()
        dialog.grrm_nsample_check.setChecked(False)
        assert dialog.grrm_nsample_check.isChecked()
    finally:
        dialog.close()
        parent.close()


def test_every_program_refreshes_input_preview_when_its_settings_change(qt_app) -> None:
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0)]))
    try:
        dialog.program_combo.setCurrentText("Gaussian")
        before = dialog.input_text_edit.toPlainText(); dialog.gaussian_method_combo.setCurrentText("HF")
        assert dialog.input_text_edit.toPlainText() != before
        dialog.program_combo.setCurrentText("xTB")
        before = dialog.input_text_edit.toPlainText(); dialog.xtb_method_combo.setCurrentText("GFN1-xTB")
        assert dialog.input_text_edit.toPlainText() != before
        dialog.program_combo.setCurrentText("PSI4")
        before = dialog.input_text_edit.toPlainText(); dialog.gaussian_method_combo.setCurrentText("PBE0")
        assert dialog.input_text_edit.toPlainText() != before
        dialog.program_combo.setCurrentText("LAMMPS")
        before = dialog.input_text_edit.toPlainText(); dialog.job_combo.setCurrentText("エネルギー計算")
        assert dialog.input_text_edit.toPlainText() != before
        dialog.program_combo.setCurrentText("GRRM17")
        dialog.job_combo.setCurrentText("SC-AFIR")
        before = dialog.input_text_edit.toPlainText(); dialog.grrm_gamma_spin.setValue(321)
        assert dialog.input_text_edit.toPlainText() != before
        assert dialog.grrm_gauinpb_edit.maximumHeight() >= 140
        assert dialog.grrm_option_keyword_combo.findData("DownDC") >= 0
    finally:
        dialog.close()
