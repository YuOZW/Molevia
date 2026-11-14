from __future__ import annotations

import logging
import shlex
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.calculation_jobs import CalculationJobStatus
from molecule_editor.core.calculation_profiles import (
    load_calculation_profile,
    profile_from_calculation_input,
    save_calculation_profile,
)
from molecule_editor.core.gaussian_input_writer import write_gaussian_input
from molecule_editor.core.remote_profiles import RemoteProfile, load_remote_profiles
from molecule_editor.core.remote_transport import SubprocessSshTransport
from molecule_editor.core.remote_jobs import RemoteJobPackage
from molecule_editor.core.remote_submit_preview import build_remote_submit_preview
from molecule_editor.core.remote_workflows import build_remote_job_package, run_mockable_remote_workflow, run_remote_package_workflow
from molecule_editor.core.xtb_input_writer import write_xtb_input, xtb_command_line, xtb_run_args
from molecule_editor.core.psi4_input_writer import write_psi4_input
from molecule_editor.core.lammps_input_writer import write_lammps_input
from molecule_editor.core.grrm17_input_writer import write_grrm17_input
from molecule_editor.core.preferences_runtime import resolve_program_command
from molecule_editor.gui.calculation_setup.execution_tab import (
    default_gaussian_executable,
    default_lammps_executable,
    default_psi4_executable,
    default_xtb_executable,
)
from molecule_editor.gui.file_dialogs import get_open_file_name, get_save_file_name
from molecule_editor.core.job_dashboard_integration import JobDashboardIntegrationModel, built_in_scheduler_profiles, discover_output_candidates
from molecule_editor.gui.message_boxes import safe_warning

_LOG = logging.getLogger(__name__)


class CalculationSetupExecutionMixin:
    def apply_calculation_import(self, imported) -> None:
        """Apply a GUI-neutral calculation-input import result to this dialog."""
        self._gaussian_link1_plan = None
        if imported is None:
            self.import_notice_label.hide()
            self.update_input_text()
            return
        from molecule_editor.core.calculation_input_import import calculation_input_settings
        from molecule_editor.core.calculation_input import Program

        self._apply_profile_settings(calculation_input_settings(imported.calculation_input))
        if imported.calculation_input.program == Program.GAUSSIAN and len(imported.calculation_input.steps) > 1:
            from molecule_editor.core.gaussian_link1 import plan_from_calculation

            self._gaussian_link1_plan = plan_from_calculation(imported.calculation_input)
            self.update_input_text()
        fidelity = "入力設定を復元" if imported.fidelity == "exact" else "計算結果から部分復元"
        notes = " ".join(str(item) for item in imported.warnings if item)
        self.import_notice_label.setText(f"{fidelity}。{notes}".strip())
        self.import_notice_label.setVisible(True)

    def _ensure_remote_profiles(self) -> list[RemoteProfile]:
        profiles = list(getattr(self, "_remote_profiles", []) or [])
        if not profiles:
            prefs = self._main_window_preferences() if hasattr(self, "_main_window_preferences") else None
            profiles = built_in_scheduler_profiles(defaults=getattr(prefs, "remote_defaults", None))
            self._remote_profiles = profiles
        return profiles


    def _refresh_remote_profile_combo(self) -> None:
        if not hasattr(self, "remote_profile_combo"):
            return
        current = self.remote_profile_combo.currentText().strip()
        self.remote_profile_combo.blockSignals(True)
        self.remote_profile_combo.clear()
        for profile in self._ensure_remote_profiles():
            self.remote_profile_combo.addItem(profile.name)
        if current:
            idx = self.remote_profile_combo.findText(current)
            if idx >= 0:
                self.remote_profile_combo.setCurrentIndex(idx)
        elif self.remote_profile_combo.count():
            prefs = self._main_window_preferences() if hasattr(self, "_main_window_preferences") else None
            defaults = getattr(prefs, "remote_defaults", None)
            preferred = str(getattr(defaults, "profile_id", "") or "").strip()
            idx = self.remote_profile_combo.findText(preferred) if preferred else -1
            if idx < 0:
                scheduler = str(getattr(defaults, "scheduler", "") or "").strip().lower()
                scheduler = "shell" if scheduler == "none" else scheduler
                profiles = self._ensure_remote_profiles()
                for row, profile in enumerate(profiles):
                    if str(profile.scheduler.value).lower() == scheduler:
                        idx = row
                        break
            if idx >= 0:
                self.remote_profile_combo.setCurrentIndex(idx)
        self.remote_profile_combo.blockSignals(False)
        self._update_remote_profile_summary()


    def _selected_remote_profile(self) -> RemoteProfile:
        profiles = self._ensure_remote_profiles()
        if hasattr(self, "remote_profile_combo"):
            name = self.remote_profile_combo.currentText().strip()
            for profile in profiles:
                if profile.name == name:
                    return profile
        return profiles[0]


    def _update_remote_profile_summary(self) -> None:
        if not hasattr(self, "remote_profile_summary_label"):
            return
        profile = self._selected_remote_profile()
        summary = (
            f"profile={profile.name}; target={profile.ssh_target or '(empty)'}; "
            f"scheduler={profile.scheduler.value}; workdir={profile.remote_workdir}"
        )
        self.remote_profile_summary_label.setText(summary)


    def _is_placeholder_remote_profile(self, profile: RemoteProfile) -> bool:
        host = profile.host.strip().lower()
        return not host or host.endswith("example.jp") or host.endswith("example.com")


    def _load_remote_profiles_file(self) -> None:
        path, _ = get_open_file_name(
            self,
            title="Remote profile JSONを読み込み",
            file_filter="Molevia remote profiles (*.json)",
        )
        if not path:
            return
        try:
            profiles = load_remote_profiles(path)
            if not profiles:
                raise ValueError("選択したファイルにリモートプロファイルが見つかりません。")
            self._remote_profiles = profiles
            self._refresh_remote_profile_combo()
            self._append_run_log(f"リモートプロファイルを読み込みました: {path}\n")
        except Exception as exc:
            _LOG.exception("Failed to load remote profiles")
            safe_warning(self, "リモートプロファイル", str(exc))


    def _remote_job_model(self) -> JobDashboardModel:
        model = getattr(self, "_job_dashboard_model", None)
        if model is None:
            model = JobDashboardIntegrationModel.from_store()
            self._job_dashboard_model = model
        return model


    def _manage_remote_profiles(self) -> None:
        from molecule_editor.gui.remote_profile_dialog import RemoteProfileManagerDialog
        from molecule_editor.gui.remote_profile_dialog_model import RemoteProfileManagerModel

        dialog = RemoteProfileManagerDialog(RemoteProfileManagerModel(self._ensure_remote_profiles()), self)
        dialog.profilesChanged.connect(self._set_remote_profiles_from_manager)
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self._set_remote_profiles_from_manager(dialog.profiles())


    def _set_remote_profiles_from_manager(self, profiles: list[RemoteProfile]) -> None:
        if profiles:
            self._remote_profiles = list(profiles)
            self._refresh_remote_profile_combo()


    def _show_remote_submit_preview(self) -> None:
        profile = self._selected_remote_profile()
        calc = self._current_calculation_input()
        try:
            preview = build_remote_submit_preview(calc, profile)
        except Exception as exc:
            _LOG.exception("Remote submit preview failed")
            safe_warning(self, "投入プレビュー", str(exc))
            return
        from molecule_editor.gui.remote_submit_preview import RemoteSubmitPreviewDialog

        dialog = RemoteSubmitPreviewDialog(preview, self)
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self._remote_last_preview = preview.with_user_script(dialog.accepted_script_text())
            self._append_run_log("\n[リモート投入プレビュー]\n" + self._remote_last_preview.summary_text() + "\n")


    def _submit_remote_job_from_dialog(self) -> None:
        profile = self._selected_remote_profile()
        calc = self._current_calculation_input()
        program = self.program_combo.currentText() if hasattr(self, "program_combo") else calc.program.value
        if self._is_placeholder_remote_profile(profile):
            safe_warning(
                self,
                "リモート投入",
                "実在するリモートプロファイルを読み込んでから投入してください。\n"
                "デフォルトの cluster.example.jp は安全なプレースホルダーです。",
            )
            return
        try:
            stage_dir = self._work_dir() / "remote_stage" / self._safe_title()
            preview = getattr(self, "_remote_last_preview", None)
            if preview is not None and getattr(preview, "dirty", False):
                base_package = build_remote_job_package(calc, profile)
                package = RemoteJobPackage(
                    job_name=base_package.job_name,
                    program_id=base_package.program_id,
                    input_filename=base_package.input_filename,
                    input_text=base_package.input_text,
                    submit_script_text=preview.script_for_submission,
                    scheduler=base_package.scheduler,
                    remote_paths=base_package.remote_paths,
                    extra_files=base_package.extra_files,
                )
                package, state = run_remote_package_workflow(package, profile, SubprocessSshTransport(), local_stage_dir=stage_dir)
            else:
                package, state = run_mockable_remote_workflow(calc, profile, SubprocessSshTransport(), local_stage_dir=stage_dir)
            self._remote_last_package = package
            self._remote_last_state = state
            self._remote_job_model().upsert(state)
            self._append_run_log(
                "\n[リモート投入] "
                f"{program} ジョブ={state.job_name} 状態={state.status.value} ID={state.remote_job_id or '(保留)'}\n"
            )
            if hasattr(self, "remote_status_label"):
                self.remote_status_label.setText(f"リモートジョブ: {state.status.value}; ID={state.remote_job_id or '(なし)'}")
            self._show_job_dashboard()
        except Exception as exc:
            _LOG.exception("Remote submit failed")
            safe_warning(self, "リモート投入", str(exc))


    def _show_job_dashboard(self) -> None:
        from molecule_editor.gui.job_dashboard import RemoteJobDashboardDialog

        dialog = getattr(self, "_job_dashboard_dialog", None)
        if dialog is not None and dialog.isVisible():
            dialog.raise_()
            dialog.activateWindow()
            return
        dialog = RemoteJobDashboardDialog(
            model=self._remote_job_model(),
            profiles=self._ensure_remote_profiles(),
            parent=self,
        )
        if hasattr(self, "resultFilesReady"):
            dialog.resultFilesReady.connect(self.resultFilesReady.emit)
        self._job_dashboard_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()


    def _browse_work_dir(self) -> None:
        current = self.work_dir_edit.text().strip() if hasattr(self, "work_dir_edit") else ""
        directory = QtWidgets.QFileDialog.getExistingDirectory(self, "作業フォルダを選択", current or str(Path.home()))
        if directory:
            self.work_dir_edit.setText(directory)


    def _browse_executable(self, target: QtWidgets.QLineEdit) -> None:
        current = target.text().strip()
        path, _ = get_open_file_name(
            self,
            title="実行ファイルを選択",
            file_filter="すべてのファイル (*.*)",
            preferred_path=current or None,
        )
        if path:
            target.setText(path)


    def _save_profile(self) -> None:
        default_name = f"{self._safe_title()}_{self.program_combo.currentText()}_profile.json"
        path, _ = get_save_file_name(
            self,
            title="計算プロファイルを保存",
            suggested_name=default_name,
            file_filter="Molevia profile (*.json)",
        )
        if not path:
            return
        try:
            profile = profile_from_calculation_input(self._current_calculation_input(), name=Path(path).stem)
            save_calculation_profile(profile, path)
            self._append_run_log(f"計算プロファイルを保存しました: {path}\n")
        except Exception as exc:
            _LOG.exception("Failed to save calculation profile")
            safe_warning(self, "プロファイル保存", str(exc))


    def _load_profile(self) -> None:
        path, _ = get_open_file_name(
            self,
            title="計算プロファイルを読み込み",
            file_filter="Molevia profile (*.json)",
        )
        if not path:
            return
        try:
            profile = load_calculation_profile(path)
            self._apply_profile_settings(profile.settings)
            self._append_run_log(f"計算プロファイルを読み込みました: {path}\n")
        except Exception as exc:
            _LOG.exception("Failed to load calculation profile")
            safe_warning(self, "プロファイル読込", str(exc))


    def _apply_profile_settings(self, settings: dict) -> None:
        program = settings.get("program") or settings.get("program", "Gaussian")
        if isinstance(program, str) and program in {"Gaussian", "GRRM17", "xTB", "PSI4", "LAMMPS"}:
            self.program_combo.setCurrentText(program)
        self.charge_spin.setValue(int(settings.get("charge", self.charge_spin.value())))
        self.multiplicity_spin.setValue(int(settings.get("multiplicity", self.multiplicity_spin.value())))
        steps = settings.get("steps") or []
        if not steps:
            self.update_input_text()
            return
        step = steps[0]
        job_type = step.get("job_type", "optimization")
        if self.program_combo.currentText() == "Gaussian":
            job_labels = {
                "energy": "SP",
                "optimization": "Opt",
                "frequency": "Freq",
                "optimization_frequency": "Opt+Freq",
                "td": "TD",
                "nmr": "NMR",
                "irc": "IRC",
                "scan": "Scan",
            }
        else:
            job_labels = {
                "energy": "エネルギー計算",
                "optimization": "構造最適化",
                "frequency": "振動数計算",
                "optimization_frequency": "構造最適化＋振動数計算",
                "irc": "IRC",
            }
        if job_type in job_labels:
            self.job_combo.setCurrentText(job_labels[job_type])
        grrm = step.get("grrm_options") or {}
        if grrm:
            requested_job = str(grrm.get("job_type", "SC-AFIR"))
            matching_job = next(
                (self.job_combo.itemText(index) for index in range(self.job_combo.count()) if self.job_combo.itemText(index).casefold() == requested_job.casefold()),
                requested_job,
            )
            self.job_combo.setCurrentText(matching_job)
            self.grrm_method_combo.setCurrentText(str(grrm.get("method", self.grrm_method_combo.currentText())))
            self.grrm_basis_combo.setCurrentText(str(grrm.get("basis", self.grrm_basis_combo.currentText())))
            self._grrm_route_text = str(grrm.get("route_text", ""))
            self.grrm_add_interaction_check.setChecked(bool(grrm.get("add_interaction_enabled", False)))
            self.grrm_gamma_spin.setValue(float(grrm.get("gamma", self.grrm_gamma_spin.value())))
            self.grrm_gamma_set_check.setChecked(grrm.get("gamma_set") is not None)
            if grrm.get("gamma_set") is not None: self.grrm_gamma_set_spin.setValue(float(grrm["gamma_set"]))
            self.grrm_target_edit.setText(",".join(str(value) for value in (grrm.get("target_atoms") or ())))
            self.grrm_part_numbers_edit.setText(",".join(str(value) for value in (grrm.get("mc_part_numbers") or ())))
            part_groups: dict[int, list[int]] = {}
            for atom_number, part_number in enumerate(grrm.get("mc_part_numbers") or (), 1):
                if int(part_number) > 0:
                    part_groups.setdefault(int(part_number), []).append(atom_number)
            self.grrm_parts_table.setRowCount(0)
            for _part_number, atoms in sorted(part_groups.items()):
                self._add_grrm_part_row(tuple(atoms))
            while self.grrm_parts_table.rowCount() < 2:
                self._add_grrm_part_row()
            self.grrm_fragment_1_edit.setText(",".join(str(value) for value in (grrm.get("mc_fragment_1") or ())))
            self.grrm_fragment_2_edit.setText(",".join(str(value) for value in (grrm.get("mc_fragment_2") or ())))
            fragments = grrm.get("interaction_fragments") or [grrm.get("mc_fragment_1") or (), grrm.get("mc_fragment_2") or ()]
            self.grrm_fragments_table.setRowCount(0)
            for fragment in fragments:
                self._add_grrm_fragment_row(tuple(int(value) for value in fragment))
            self.grrm_interaction_pairs_edit.setPlainText("\n".join(str(value) for value in (grrm.get("interaction_pairs") or ())))
            self.grrm_nfault_check.setChecked(grrm.get("n_fault") is not None)
            if grrm.get("n_fault") is not None: self.grrm_nfault_spin.setValue(int(grrm["n_fault"]))
            self.grrm_nsample_check.setChecked(grrm.get("n_sample") is not None)
            if grrm.get("n_sample") is not None: self.grrm_nsample_spin.setValue(int(grrm["n_sample"]))
            self.grrm_find_udc_check.setChecked(bool(grrm.get("sc_find_udc", False)))
            self.grrm_no_bond_rearrange_check.setChecked(bool(grrm.get("no_bond_rearrange", False)))
            self.grrm_max_path_check.setChecked(grrm.get("max_path") is not None)
            if grrm.get("max_path") is not None: self.grrm_max_path_spin.setValue(int(grrm["max_path"]))
            self.grrm_infile_edit.setText(str(grrm.get("infile", "")))
            self.grrm_link_edit.setText(str(grrm.get("external_link", "")))
            self.grrm_gaumem_check.setChecked(grrm.get("gau_memory_mw") is not None)
            if grrm.get("gau_memory_mw") is not None: self.grrm_gaumem_spin.setValue(int(grrm["gau_memory_mw"]))
            self.grrm_gauproc_check.setChecked(grrm.get("gau_processors") is not None)
            if grrm.get("gau_processors") is not None: self.grrm_gauproc_spin.setValue(int(grrm["gau_processors"]))
            self.grrm_gauinpb_edit.setPlainText("\n".join(grrm.get("gaussian_input_bottom", []) or []))
            self.grrm_extra_options_edit.setPlainText("\n".join(grrm.get("extra_options", []) or []))
            self.grrm_external_atoms_edit.setText(",".join(str(value) for value in (grrm.get("external_atoms") or ())))
            self.grrm_frozen_atoms_edit.setText(",".join(str(value) for value in (grrm.get("frozen_atoms") or ())))
            self.grrm_option_table.setRowCount(0)
            for pair in (grrm.get("guided_options", []) or []):
                if isinstance(pair, (list, tuple)) and len(pair) == 2:
                    self._append_grrm_guided_option(str(pair[0]), str(pair[1]))
            product = grrm.get("product_coordinates", []) or []
            self.grrm_product_edit.setPlainText("\n".join(f"{row.get('symbol', 'C')} {row.get('x', 0)} {row.get('y', 0)} {row.get('z', 0)}" for row in product if isinstance(row, dict)))
            reactant = grrm.get("reactant_coordinates", []) or []
            self.grrm_reactant_edit.setPlainText("\n".join(f"{row.get('symbol', 'C')} {row.get('x', 0)} {row.get('y', 0)} {row.get('z', 0)}" for row in reactant if isinstance(row, dict)))
            self._grrm_verbatim_options = tuple(str(line) for line in (grrm.get("verbatim_options", ()) or ()))
        g = step.get("gaussian_options") or {}
        if g:
            self.gaussian_method_combo.setCurrentText(str(g.get("method", self.gaussian_method_combo.currentText())))
            self.basis_combo.setCurrentText(str(g.get("basis", self.basis_combo.currentText())))
            self.restriction_combo.setCurrentText(str(g.get("spin_restriction", self.restriction_combo.currentText())))
            self.dispersion_combo.setCurrentText(str(g.get("dispersion", self.dispersion_combo.currentText()) or "なし"))
            self.gaussian_solvent_method_combo.setCurrentText(str(g.get("solvent_method", "なし") or "なし"))
            self.gaussian_solvent_combo.setCurrentText(str(g.get("solvent", "なし") or "なし"))
            self.opt_convergence_combo.setCurrentText(str(g.get("opt_option", "デフォルト") or "デフォルト"))
            self.freq_option_combo.setCurrentText(str(g.get("freq_option", "デフォルト") or "デフォルト"))
            self.integral_grid_combo.setCurrentText(str(g.get("integral_grid", "デフォルト") or "デフォルト"))
            self.pop_analysis_combo.setCurrentText(str(g.get("population", "なし") or "なし"))
            self.guess_combo.setCurrentText(str(g.get("guess", "デフォルト") or "デフォルト"))
            link0 = g.get("link0") or {}
            self.chk_name_edit.setText(str(link0.get("chk", "")))
            self.oldchk_name_edit.setText(str(link0.get("oldchk", "")))
            self.rwf_name_edit.setText(str(link0.get("rwf", "")))
            self.nproc_spin.setValue(int(link0.get("nprocshared", self.nproc_spin.value())))
            self.memory_spin.setValue(int(link0.get("memory_gb", self.memory_spin.value())))
            td = g.get("td") or {}
            self.excited_state_check.setChecked(bool(td.get("enabled", False)))
            self.td_nstates_spin.setValue(int(td.get("nstates", self.td_nstates_spin.value())))
            self.td_root_spin.setValue(int(td.get("root", self.td_root_spin.value())))
            self.td_spin_combo.setCurrentText(str(td.get("spin", "指定なし") or "指定なし"))
            scf = g.get("scf") or {}
            self.scf_combo.setCurrentText(str(scf.get("convergence", "デフォルト") or "デフォルト"))
            self.scf_max_cycles_spin.setValue(int(scf.get("max_cycles", self.scf_max_cycles_spin.value())))
            modred = g.get("modredundant") or {}
            self.scan_modredundant_edit.setPlainText("\n".join(modred.get("lines", []) or []))
            self.additional_input_edit.setPlainText("\n".join(g.get("additional_input", []) or []))
            self.extra_keywords_edit.setText(" ".join(g.get("extra_keywords", []) or []))
        x = step.get("xtb_options") or {}
        if x:
            self.xtb_method_combo.setCurrentText(str(x.get("method", self.xtb_method_combo.currentText())))
            self.xtb_solvent_method_combo.setCurrentText(str(x.get("solvent_method", "なし") or "なし"))
            self.xtb_solvent_combo.setCurrentText(str(x.get("solvent", "なし") or "なし"))
            self.xtb_opt_level_combo.setCurrentText(str(x.get("opt_level", "normal") or "normal"))
            self.xtb_hessian_after_opt_check.setChecked(bool(x.get("hessian_after_opt", False)))
            self.xtb_parallel_spin.setValue(int(x.get("parallel", self.xtb_parallel_spin.value())))
            self.xtb_accuracy_spin.setValue(float(x.get("accuracy", self.xtb_accuracy_spin.value())))
            self.xtb_etemp_spin.setValue(int(x.get("electronic_temperature", self.xtb_etemp_spin.value())))
            self.xtb_iterations_spin.setValue(int(x.get("iterations", self.xtb_iterations_spin.value())))
            self.xtb_gradient_check.setChecked(bool(x.get("gradient", False)))
            self.xtb_extra_flags_edit.setText(" ".join(x.get("extra_flags", []) or []))
            self.xtb_constraints_edit.setPlainText("\n".join(x.get("constraints", []) or []))
            self.xtb_md_enabled_check.setChecked(bool(x.get("md_enabled", False)))
            self.xtb_md_temperature_spin.setValue(float(x.get("md_temperature", 300.0)))
            self.xtb_md_time_spin.setValue(float(x.get("md_time_ps", 5.0)))
            self.xtb_md_timestep_spin.setValue(float(x.get("md_timestep_fs", 1.0)))
            self.xtb_md_dump_spin.setValue(float(x.get("md_dump_fs", 50.0)))
        self._on_program_changed()
        self._on_job_changed()
        self.update_input_text()


    def _sync_execution_defaults(self) -> None:
        if not hasattr(self, "work_dir_edit"):
            return
        title = self._safe_title()
        work_dir = self.work_dir_edit.text().strip()
        if not work_dir:
            if self.molecule is not None and getattr(self.molecule, "path", ""):
                work_dir = str(Path(str(self.molecule.path)).resolve().parent)
            else:
                work_dir = str(Path.cwd())
            self.work_dir_edit.setText(work_dir)
        program = self.program_combo.currentText() if hasattr(self, "program_combo") else "Gaussian"
        current_input = self.input_file_edit.text().strip().lower()
        if program == "xTB":
            if not current_input or current_input.endswith((".gjf", ".com", ".dat", ".lmp")):
                self.input_file_edit.setText(f"{title}.xyz")
            if not self.output_log_edit.text().strip():
                self.output_log_edit.setText(f"{title}_xtb.log")
            if not self.xtb_exe_edit.text().strip():
                self.xtb_exe_edit.setText(self._default_xtb_executable())
        elif program == "GRRM17":
            if not current_input or current_input.endswith((".gjf", ".xyz", ".dat", ".lmp")):
                self.input_file_edit.setText(f"{title}.com")
            if not self.output_log_edit.text().strip():
                self.output_log_edit.setText(f"{title}_grrm17.log")
        elif program == "PSI4":
            if not current_input or current_input.endswith((".gjf", ".com", ".xyz", ".lmp")):
                self.input_file_edit.setText(f"{title}.dat")
            if not self.output_log_edit.text().strip():
                self.output_log_edit.setText(f"{title}_psi4.out")
            if hasattr(self, "psi4_exe_edit") and not self.psi4_exe_edit.text().strip():
                self.psi4_exe_edit.setText(self._default_psi4_executable())
        elif program == "LAMMPS":
            if not current_input or current_input.endswith((".gjf", ".com", ".xyz", ".dat")):
                self.input_file_edit.setText("in.lammps")
            if not self.output_log_edit.text().strip():
                self.output_log_edit.setText("log.lammps")
            if hasattr(self, "lammps_exe_edit") and not self.lammps_exe_edit.text().strip():
                self.lammps_exe_edit.setText(self._default_lammps_executable())
        else:
            if not current_input or current_input.endswith((".xyz", ".dat", ".lmp")):
                self.input_file_edit.setText(f"{title}.gjf")
            if not self.output_log_edit.text().strip() or "_xtb" in self.output_log_edit.text().lower():
                self.output_log_edit.setText(f"{title}.log")
            if not self.gaussian_exe_edit.text().strip():
                self.gaussian_exe_edit.setText(self._default_gaussian_executable())


    def _main_window_preferences(self):
        parent = self.parent() if hasattr(self, "parent") else None
        return getattr(parent, "preferences", None)

    def _default_gaussian_executable(self) -> str:
        prefs = self._main_window_preferences()
        configured = str(getattr(getattr(prefs, "program_paths", None), "gaussian_command", "") or "").strip()
        return resolve_program_command(configured) or default_gaussian_executable()


    def _default_xtb_executable(self) -> str:
        prefs = self._main_window_preferences()
        configured = str(getattr(getattr(prefs, "program_paths", None), "xtb_command", "") or "").strip()
        resolved = resolve_program_command(configured)
        if resolved:
            return resolved
        root = Path(__file__).resolve().parents[1]
        return default_xtb_executable(root)


    def _default_psi4_executable(self) -> str:
        prefs = self._main_window_preferences()
        configured = str(getattr(getattr(prefs, "program_paths", None), "psi4_command", "") or "").strip()
        return resolve_program_command(configured) or default_psi4_executable()


    def _default_lammps_executable(self) -> str:
        prefs = self._main_window_preferences()
        configured = str(getattr(getattr(prefs, "program_paths", None), "lammps_command", "") or "").strip()
        return resolve_program_command(configured) or default_lammps_executable()


    def _work_dir(self) -> Path:
        text = self.work_dir_edit.text().strip() if hasattr(self, "work_dir_edit") else ""
        path = Path(text or Path.cwd()).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        return path


    def _input_path(self) -> Path:
        work = self._work_dir()
        if self.program_combo.currentText() == "xTB":
            default_name = self._safe_title() + ".xyz"
        elif self.program_combo.currentText() == "GRRM17":
            default_name = self._safe_title() + ".com"
        elif self.program_combo.currentText() == "PSI4":
            default_name = self._safe_title() + ".dat"
        elif self.program_combo.currentText() == "LAMMPS":
            default_name = "in.lammps"
        else:
            default_name = self._safe_title() + ".gjf"
        name = self.input_file_edit.text().strip() or default_name
        path = Path(name)
        if not path.is_absolute():
            path = work / path
        return path


    def _log_path(self) -> Path:
        work = self._work_dir()
        name = self.output_log_edit.text().strip() or f"{self._safe_title()}.log"
        path = Path(name)
        if not path.is_absolute():
            path = work / path
        return path


    def save_input_files(self) -> None:
        try:
            paths = self._write_current_input_files()
        except Exception as exc:
            _LOG.exception("Failed to save calculation input")
            self._set_job_state(CalculationJobStatus.INPUT_SAVE_FAILED, message=str(exc))
            safe_warning(self, "入力保存エラー", str(exc))
            return
        self._job_state.mark_input_saved(
            program=self.program_combo.currentText(),
            work_dir=self._work_dir(),
            input_paths=paths,
        )
        self._refresh_job_status_label()
        self._append_run_log("入力ファイルを保存しました:\n" + "\n".join(str(p) for p in paths) + "\n")


    def _write_current_input_files(self) -> list[Path]:
        program = self.program_combo.currentText()
        input_path = self._input_path()
        input_path.parent.mkdir(parents=True, exist_ok=True)
        calc = self._current_calculation_input()
        if program == "xTB":
            return write_xtb_input(calc, input_path, command_path=input_path.with_suffix(".xtb_command.txt"))
        if program == "PSI4":
            return [write_psi4_input(calc, input_path)]
        if program == "LAMMPS":
            return write_lammps_input(calc, input_path)
        if program == "GRRM17":
            return [write_grrm17_input(calc, input_path)]
        return [write_gaussian_input(calc, input_path)]


    def _build_xtb_command_line(self, xyz_name: str | None = None) -> str:
        xyz_name = xyz_name or self._input_path().name
        return xtb_command_line(self._current_calculation_input(), xyz_name=xyz_name)


    def _xtb_run_args(self, *, include_xyz: bool = True) -> list[str]:
        return xtb_run_args(self._current_calculation_input(), xyz_name=self._input_path().name, include_xyz=include_xyz)


    def run_current_job(self) -> None:
        program = self.program_combo.currentText() if hasattr(self, "program_combo") else "Gaussian"
        if program == "Gaussian":
            self._submit_remote_job_from_dialog()
            return
        if program == "GRRM17":
            safe_warning(self, "GRRM17の実行", "GRRM17は入力ファイル保存のみ対応しています。保存した入力ファイルを、ご利用のGRRM環境で実行してください。")
            return
        if self._process is not None and self._process.state() != QtCore.QProcess.ProcessState.NotRunning:
            safe_warning(self, "計算実行", "既に実行中です。")
            return
        try:
            input_paths = self._write_current_input_files()
        except Exception as exc:
            _LOG.exception("Failed to save calculation input before run")
            self._set_job_state(CalculationJobStatus.INPUT_SAVE_FAILED, message=str(exc))
            safe_warning(self, "計算実行", f"入力保存に失敗しました。\n\n{exc}")
            return
        work_dir = self._work_dir()
        if program == "xTB":
            exe = self.xtb_exe_edit.text().strip() or self._default_xtb_executable()
        elif program == "PSI4":
            exe = self.psi4_exe_edit.text().strip() or self._default_psi4_executable()
        elif program == "LAMMPS":
            exe = self.lammps_exe_edit.text().strip() or self._default_lammps_executable()
        else:
            exe = self.gaussian_exe_edit.text().strip() or self._default_gaussian_executable()
        if not exe:
            message = f"{program} の実行ファイルが見つかりません。入力ファイル保存のみ利用してください。"
            _LOG.warning("Executable missing for %s", program)
            self._set_job_state(CalculationJobStatus.EXECUTABLE_MISSING, message=message)
            safe_warning(self, "計算実行", message)
            return
        try:
            self._run_log_path = self._log_path()
            self._run_log_path.parent.mkdir(parents=True, exist_ok=True)
            self._run_log_path.write_text("", encoding="utf-8")
        except Exception as exc:
            _LOG.exception("Failed to initialize calculation log file")
            self._set_job_state(CalculationJobStatus.ERROR, message=str(exc))
            safe_warning(self, "計算実行", f"ログファイルの準備に失敗しました。\n\n{exc}")
            return
        self.run_log_edit.clear()
        self._last_result_candidates = []
        self._process_writes_primary_log = program == "PSI4"

        self._process = QtCore.QProcess(self)
        self._process.setWorkingDirectory(str(work_dir))
        self._process.setProcessChannelMode(QtCore.QProcess.ProcessChannelMode.SeparateChannels)
        self._process.readyReadStandardOutput.connect(self._on_process_stdout)
        self._process.readyReadStandardError.connect(self._on_process_stderr)
        self._process.finished.connect(self._on_process_finished)
        self._process.errorOccurred.connect(self._on_process_error)
        self.run_button.setEnabled(False)
        self.stop_button.setEnabled(True)

        if program == "xTB":
            args = self._xtb_run_args(include_xyz=True)
            command = " ".join([shlex.quote(exe), *(shlex.quote(a) for a in args)])
            self._job_state.start(
                program=program,
                work_dir=work_dir,
                executable=exe,
                command=command,
                log_path=self._run_log_path,
                input_paths=input_paths,
            )
            self._refresh_job_status_label()
            _LOG.info("Starting calculation: %s", command)
            self._append_run_log("$ " + command + "\n")
            self._process.start(exe, args)
        elif program == "PSI4":
            args = [str(self._input_path()), str(self._log_path())]
            command = " ".join([shlex.quote(exe), *(shlex.quote(a) for a in args)])
            self._job_state.start(
                program=program, work_dir=work_dir, executable=exe, command=command,
                log_path=self._run_log_path, input_paths=input_paths,
            )
            self._refresh_job_status_label()
            _LOG.info("Starting calculation: %s", command)
            self._append_run_log("$ " + command + "\n", persist=False)
            self._process.start(exe, args)
        elif program == "LAMMPS":
            # Capture stdout ourselves so the selected Molevia log is the only
            # primary log file and LAMMPS does not concurrently append to it.
            args = ["-log", "none", "-in", str(self._input_path())]
            command = " ".join([shlex.quote(exe), *(shlex.quote(a) for a in args)])
            self._job_state.start(
                program=program, work_dir=work_dir, executable=exe, command=command,
                log_path=self._run_log_path, input_paths=input_paths,
            )
            self._refresh_job_status_label()
            _LOG.info("Starting calculation: %s", command)
            self._append_run_log("$ " + command + "\n")
            self._process.start(exe, args)
        else:
            command = self._gaussian_shell_command(exe, self._input_path(), self._log_path())
            self._job_state.start(
                program=program, work_dir=work_dir, executable=exe, command=command,
                log_path=self._run_log_path, input_paths=input_paths,
            )
            self._refresh_job_status_label()
            _LOG.info("Starting calculation: %s", command)
            self._append_run_log("$ " + command + "\n")
            if sys.platform.startswith("win"):
                self._process.start("cmd.exe", ["/C", command])
            else:
                self._process.start("/bin/sh", ["-lc", command])


    def _gaussian_shell_command(self, exe: str, input_path: Path, log_path: Path) -> str:
        if sys.platform.startswith("win"):
            def q(value: object) -> str:
                text = str(value)
                return '"' + text.replace('\"', '\\"') + '"'
            return f"{q(exe)} {q(input_path)} > {q(log_path)} 2>&1"
        exe_q = shlex.quote(str(exe))
        inp_q = shlex.quote(str(input_path))
        log_q = shlex.quote(str(log_path))
        return f"{exe_q} {inp_q} > {log_q} 2>&1"


    def stop_current_job(self) -> None:
        if self._process is None:
            return
        if self._process.state() != QtCore.QProcess.ProcessState.NotRunning:
            self._set_job_state(CalculationJobStatus.STOPPING)
            _LOG.info("Stopping calculation: %s", self._job_state.command)
            self._append_run_log("\n[ユーザーが停止を要求しました]\n")
            self._process.kill()


    def _append_run_log(self, text: str, *, persist: bool = True) -> None:
        if not text:
            return
        if hasattr(self, "run_log_edit"):
            self.run_log_edit.moveCursor(QtGui.QTextCursor.MoveOperation.End)
            self.run_log_edit.insertPlainText(text)
            self.run_log_edit.moveCursor(QtGui.QTextCursor.MoveOperation.End)
        if persist and self._run_log_path is not None:
            try:
                with self._run_log_path.open("a", encoding="utf-8", errors="replace") as f:
                    f.write(text)
            except Exception:
                _LOG.exception("Failed to append calculation log: %s", self._run_log_path)


    def _on_process_stdout(self) -> None:
        if self._process is None:
            return
        data = bytes(self._process.readAllStandardOutput()).decode("utf-8", errors="replace")
        self._append_run_log(data, persist=not bool(getattr(self, "_process_writes_primary_log", False)))


    def _on_process_stderr(self) -> None:
        if self._process is None:
            return
        data = bytes(self._process.readAllStandardError()).decode("utf-8", errors="replace")
        self._append_run_log(data, persist=not bool(getattr(self, "_process_writes_primary_log", False)))


    def _on_process_error(self, error: QtCore.QProcess.ProcessError) -> None:
        message = getattr(error, "name", str(error))
        _LOG.error("QProcess error for %s: %s", self._job_state.program or self.program_combo.currentText(), message)
        self._append_run_log(f"\n[QProcessエラー] {message}\n", persist=not bool(getattr(self, "_process_writes_primary_log", False)))
        self._set_job_state(CalculationJobStatus.ERROR, message=message)


    def _on_process_finished(self, exit_code: int, exit_status: QtCore.QProcess.ExitStatus) -> None:
        program = self.program_combo.currentText()
        status_text = "正常終了" if exit_code == 0 and exit_status == QtCore.QProcess.ExitStatus.NormalExit else "異常終了"
        if self._run_log_path is not None and program in {"Gaussian", "PSI4"}:
            try:
                # Gaussian/PSI4 can own their primary output file; show the final snapshot.
                text = self._run_log_path.read_text(encoding="utf-8", errors="replace")
                if text.strip():
                    self.run_log_edit.setPlainText(text)
            except Exception:
                _LOG.exception("Failed to read program-owned log: %s", self._run_log_path)
        self._append_run_log(
            f"\n[{program}終了] {status_text}; 終了コード = {exit_code}\n",
            persist=not bool(getattr(self, "_process_writes_primary_log", False)),
        )
        _LOG.info("Calculation finished: program=%s status=%s exit_code=%s", program, status_text, exit_code)
        self.run_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self._last_result_candidates = self._candidate_result_files()
        self._job_state.finish(
            exit_code=exit_code,
            exit_status=getattr(exit_status, "name", str(exit_status)),
            result_files=self._last_result_candidates,
        )
        self._refresh_job_status_label()
        if self.auto_load_results_check.isChecked() and exit_code == 0:
            self.load_result_files()


    def _candidate_result_files(self) -> list[str]:
        work = self._work_dir()
        program_text = self.program_combo.currentText() if hasattr(self, "program_combo") else ""
        program_id = {"Gaussian": "gaussian", "xTB": "xtb", "PSI4": "psi4", "LAMMPS": "lammps"}.get(program_text, program_text.lower())
        seed_candidates: list[Path] = []
        if self._run_log_path is not None:
            seed_candidates.append(self._run_log_path)
        seed_candidates.append(self._log_path())
        if program_text == "xTB":
            seed_candidates.extend(work / name for name in ("xtbopt.xyz", "xtblast.xyz", "xtb.trj", "wbo", "charges"))
            seed_candidates.append(self._input_path())
        elif program_text == "LAMMPS":
            seed_candidates.extend(work / name for name in ("log.lammps", "dump.lammpstrj", "trajectory.dump"))
        else:
            chk = self.chk_name_edit.text().strip() if hasattr(self, "chk_name_edit") else ""
            if chk:
                seed_candidates.append(work / chk)
            seed_candidates.extend(work / f"{self._safe_title()}{suffix}" for suffix in (".fchk", ".fch", ".cube", ".cub"))
        existing = [path for path in seed_candidates if path.exists()]
        plan = discover_output_candidates([*existing, *Path(work).glob("*.log"), *Path(work).glob("*.out"), *Path(work).glob("*.fchk"), *Path(work).glob("*.fch"), *Path(work).glob("*.cube"), *Path(work).glob("*.cub"), *Path(work).glob("*.xyz"), *Path(work).glob("*.dump"), *Path(work).glob("*.lammpstrj")], program_id=program_id)
        return list(plan.loadable_files)


    def load_result_files(self) -> None:
        paths = self._last_result_candidates or self._candidate_result_files()
        program_text = self.program_combo.currentText() if hasattr(self, "program_combo") else ""
        program_id = {"Gaussian": "gaussian", "xTB": "xtb", "PSI4": "psi4", "LAMMPS": "lammps"}.get(program_text, program_text.lower())
        plan = discover_output_candidates(paths, program_id=program_id)
        loadable = list(plan.loadable_files)
        if not loadable:
            safe_warning(self, "結果を読み込み", "読み込み可能な結果ファイルが見つかりません。")
            return
        self.resultFilesReady.emit(loadable)
        self._set_job_state(CalculationJobStatus.RESULTS_REQUESTED, result_files=loadable)
        self._append_run_log("\n結果ファイルの読み込みを要求しました:\n" + "\n".join(loadable) + "\n")
