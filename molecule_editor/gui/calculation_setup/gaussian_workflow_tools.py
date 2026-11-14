from __future__ import annotations

from dataclasses import replace

from molecule_editor.core.calculation_input import Program
from molecule_editor.core.gaussian_link1 import build_link1_calculation
from molecule_editor.core.gaussian_postprocess import GaussianPostprocessOptions


class GaussianWorkflowToolsMixin:
    def _open_gaussian_route_builder(self) -> None:
        from molecule_editor.gui.calculation_setup.gaussian_route_builder import GaussianRouteBuilderDialog

        calc = self._current_calculation_input()
        step = calc.first_step
        dialog = GaussianRouteBuilderDialog(step.job_type, step.gaussian_options, self)
        if dialog.exec():
            self._apply_gaussian_options_to_widgets(dialog.job_type, dialog._options_with_custom_keywords())
            self.update_input_text()

    def _open_gaussian_link1_editor(self) -> None:
        from molecule_editor.core.gaussian_link1 import plan_from_calculation
        from molecule_editor.gui.calculation_setup.gaussian_link1_editor import GaussianLink1EditorDialog

        calc = self._current_calculation_input()
        plan = getattr(self, "_gaussian_link1_plan", None) or plan_from_calculation(calc)
        dialog = GaussianLink1EditorDialog(calc.title, plan, self)
        if dialog.exec():
            self._gaussian_link1_plan = dialog.current_plan()
            self.update_input_text()

    def _open_gaussian_postprocess_panel(self) -> None:
        from molecule_editor.gui.calculation_setup.gaussian_postprocess_panel import GaussianPostprocessDialog

        calc = self._current_calculation_input()
        if calc.program != Program.GAUSSIAN:
            return
        profile = self._current_remote_profile()
        options = GaussianPostprocessOptions(
            bool(getattr(self, "_gaussian_postprocess_formchk", False)),
            tuple(getattr(self, "_gaussian_postprocess_cube_requests", ())),
            tuple(getattr(self, "_gaussian_postprocess_mo_indices", ())),
        )
        dialog = GaussianPostprocessDialog(calc, profile, options, self)
        if dialog.exec():
            options = dialog.current_options()
            self._gaussian_postprocess_formchk = options.run_formchk
            self._gaussian_postprocess_cube_requests = options.cube_requests
            self._gaussian_postprocess_mo_indices = options.mo_indices
            self.update_input_text()

    def _open_gaussian_keyword_help(self) -> None:
        from molecule_editor.gui.calculation_setup.gaussian_keyword_help import GaussianKeywordHelpDialog

        dialog = GaussianKeywordHelpDialog(self)
        dialog.exec()

    def _apply_gaussian_options_to_widgets(self, job_type, options) -> None:
        def set_combo(combo, value: str) -> None:
            if not value:
                return
            idx = combo.findText(value)
            if idx < 0:
                combo.addItem(value)
            combo.setCurrentText(value)

        job_label = {
            "energy": "エネルギー計算",
            "optimization": "構造最適化",
            "frequency": "振動数計算",
            "optimization_frequency": "構造最適化＋振動数計算",
            "irc": "IRC",
        }.get(job_type.value, "構造最適化")
        set_combo(self.job_combo, job_label)
        set_combo(self.gaussian_method_combo, options.method)
        set_combo(self.basis_combo, options.basis)
        set_combo(self.gaussian_solvent_method_combo, options.solvent_method)
        set_combo(self.gaussian_solvent_combo, options.solvent)
        self.extra_keywords_edit.setText(" ".join(options.extra_keywords))
