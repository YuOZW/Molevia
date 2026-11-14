"""Program- and job-dependent visibility for the calculation setup dialog."""

from __future__ import annotations

from typing import Iterable

from PySide6 import QtWidgets


class CalculationSetupProgramSwitchingMixin:
    def _on_program_changed(self) -> None:
        program = self.program_combo.currentText()
        is_gaussian, is_grrm = program == "Gaussian", program == "GRRM17"
        is_xtb, is_psi4, is_lammps = program == "xTB", program == "PSI4", program == "LAMMPS"
        self.gaussian_job_box.setVisible(is_gaussian)
        self.gaussian_method_box.setVisible(is_gaussian or is_psi4); self.gaussian_advanced_box.setVisible(is_gaussian or is_psi4)
        self.xtb_job_box.setVisible(is_xtb); self.xtb_method_box.setVisible(is_xtb); self.xtb_advanced_box.setVisible(is_xtb)
        self.grrm_job_box.setVisible(is_grrm); self.grrm_add_interaction_box.setVisible(is_grrm); self.grrm_method_box.setVisible(is_grrm)
        self.grrm_advanced_box.setVisible(is_grrm); self.grrm_guided_options_box.setVisible(is_grrm)
        if hasattr(self, "run_button"):
            self.run_button.setEnabled(not is_grrm)
            self.run_button.setText("実行 / Gaussianはリモート投入" if not is_grrm else "GRRM17は外部環境で実行")
        if hasattr(self, "remote_preview_button"):
            self.remote_preview_button.setEnabled(not is_grrm); self.remote_submit_button.setEnabled(not is_grrm)
        if hasattr(self, "load_results_button"): self.load_results_button.setEnabled(not is_grrm)
        job_items = self.GRRM17_JOB_TYPES if is_grrm else self.XTB_JOB_TYPES if is_xtb else self.PSI4_JOB_TYPES if is_psi4 else self.LAMMPS_JOB_TYPES if is_lammps else self.GAUSSIAN_JOB_TYPES
        self._replace_combo_items(self.job_combo, job_items, preferred="Opt" if is_gaussian else "MIN" if is_grrm else "構造最適化", editable=is_grrm)
        self._on_job_changed(); self.update_input_text(); self._sync_execution_defaults()

    def _on_job_changed(self) -> None:
        program, job = self.program_combo.currentText(), self.job_combo.currentText()
        is_gaussian, is_grrm, is_xtb = program == "Gaussian", program == "GRRM17", program == "xTB"
        if is_gaussian and job == "TD" and not self.excited_state_check.isChecked():
            self.excited_state_check.blockSignals(True); self.excited_state_check.setChecked(True); self.excited_state_check.blockSignals(False)
            self._td_auto_enabled = True
        elif is_gaussian and job != "TD" and getattr(self, "_td_auto_enabled", False):
            self.excited_state_check.blockSignals(True); self.excited_state_check.setChecked(False); self.excited_state_check.blockSignals(False)
            self._td_auto_enabled = False
        td_visible = is_gaussian and (self.excited_state_check.isChecked() or job == "TD")
        for label, widget in ((self.td_nstates_label, self.td_nstates_spin), (self.td_root_label, self.td_root_spin), (self.td_spin_label, self.td_spin_combo)):
            label.setVisible(td_visible); widget.setVisible(td_visible)
        irc_visible = is_gaussian and job == "IRC"
        for label, widget in ((self.irc_direction_label, self.irc_direction_combo), (self.irc_maxpoints_label, self.irc_maxpoints_spin)):
            label.setVisible(irc_visible); widget.setVisible(irc_visible)
        xtb_opt_visible = is_xtb and "構造最適化" in job
        self.xtb_opt_level_label.setVisible(xtb_opt_visible); self.xtb_opt_level_combo.setVisible(xtb_opt_visible)
        if is_grrm:
            self._refresh_grrm_required_inputs(job)
            self._refresh_grrm_add_interaction_inputs()
        self.grrm_product_edit.setVisible(is_grrm and (job == "FREQ" or job.startswith("SC-AFIR")))
        if is_grrm: self._refresh_grrm_option_choices()
        self.update_input_text()

    @staticmethod
    def _replace_combo_items(combo: QtWidgets.QComboBox, items: Iterable[str], preferred: str | None = None, *, editable: bool = False) -> None:
        current, items = combo.currentText().strip(), list(items)
        combo.blockSignals(True); combo.setEditable(editable); combo.clear(); combo.addItems(items)
        if current in items: combo.setCurrentText(current)
        elif preferred in items: combo.setCurrentText(preferred)
        elif items: combo.setCurrentIndex(0)
        combo.blockSignals(False)


__all__ = ["CalculationSetupProgramSwitchingMixin"]
