from __future__ import annotations


class CalculationSetupLegacyKeywordMixin:
    """Legacy preview keyword helpers kept out of the compatibility dialog.

    The Stage 4 core writers are the preferred path.  These helpers preserve the
    existing live-preview behavior until the dialog is fully replaced by program
    tabs.
    """
    def _gaussian_method_keyword(self, method: str) -> str:
        if method == "ユーザー定義" or not method:
            return "B3LYP"
        if method == "B3LYP-D3BJ":
            return "B3LYP"
        return method


    def _spin_prefix(self) -> str:
        restriction = self.restriction_combo.currentText()
        if restriction == "制限":
            return "R"
        if restriction == "非制限":
            return "U"
        if restriction == "制限開核":
            return "RO"
        return ""


    def _gaussian_job_keywords(self) -> list[str]:
        job = self.job_combo.currentText()
        if job == "エネルギー計算":
            return ["SP"]
        if job == "構造最適化":
            return [self._gaussian_opt_keyword()]
        if job == "振動数計算":
            return [self._gaussian_freq_keyword()]
        if job == "構造最適化＋振動数計算":
            return [self._gaussian_opt_keyword(), self._gaussian_freq_keyword()]
        if job == "IRC":
            direction = "Forward" if self.irc_direction_combo.currentText() == "順方向" else "Reverse"
            return [f"IRC=(CalcFC,{direction},MaxPoints={self.irc_maxpoints_spin.value()})"]
        return ["Opt"]


    def _gaussian_opt_keyword(self) -> str:
        option = self.opt_convergence_combo.currentText().strip()
        parts: list[str] = []
        if option not in {"", "デフォルト"}:
            parts.append(option)
        if hasattr(self, "scan_modredundant_edit") and self.scan_modredundant_edit.toPlainText().strip():
            parts.append("ModRedundant")
        if not parts:
            return "Opt"
        return "Opt=(" + ",".join(parts) + ")"


    def _gaussian_freq_keyword(self) -> str:
        option = self.freq_option_combo.currentText().strip()
        if option in {"", "デフォルト"}:
            return "Freq"
        return f"Freq=({option})"


    def _gaussian_dispersion_keyword(self) -> str:
        dispersion = self.dispersion_combo.currentText().strip()
        mapping = {
            "D3BJ": "EmpiricalDispersion=GD3BJ",
            "D3": "EmpiricalDispersion=GD3",
            "D2": "EmpiricalDispersion=GD2",
        }
        if self.gaussian_method_combo.currentText().strip() == "B3LYP-D3BJ" and dispersion == "なし":
            return "EmpiricalDispersion=GD3BJ"
        return mapping.get(dispersion, "")


    def _gaussian_solvent_keyword(self) -> str:
        method = self.gaussian_solvent_method_combo.currentText().strip()
        solvent = self.gaussian_solvent_combo.currentText().strip()
        if method in {"", "なし"} or solvent in {"", "なし"}:
            return ""
        return f"SCRF=({method},Solvent={solvent})"


    def _gaussian_td_keyword(self) -> str:
        if not self.excited_state_check.isChecked():
            return ""
        parts = [f"NStates={self.td_nstates_spin.value()}", f"Root={self.td_root_spin.value()}"]
        spin = self.td_spin_combo.currentText().strip()
        if spin != "指定なし":
            parts.append(spin)
        return "TD=(" + ",".join(parts) + ")"


    def _gaussian_scf_keyword(self) -> str:
        parts: list[str] = []
        scf = self.scf_combo.currentText().strip()
        if scf and scf != "デフォルト":
            parts.append(scf)
        if self.scf_max_cycles_spin.value() != 128:
            parts.append(f"MaxCycle={self.scf_max_cycles_spin.value()}")
        if not parts:
            return ""
        return "SCF=(" + ",".join(parts) + ")"


    def _gaussian_grid_keyword(self) -> str:
        grid = self.integral_grid_combo.currentText().strip()
        if grid in {"", "デフォルト"}:
            return ""
        return f"Int={grid}"


    def _combo_keyword(self, combo: QtWidgets.QComboBox, skip: set[str]) -> str:
        text = combo.currentText().strip()
        return "" if text in skip else text


    def _xtb_method_flag(self, method: str) -> str:
        mapping = {
            "GFN2-xTB": "--gfn 2",
            "GFN1-xTB": "--gfn 1",
            "GFN0-xTB": "--gfn 0",
            "GFN-FF": "--gfnff",
        }
        if method == "ユーザー定義" or not method:
            return "--gfn 2"
        return mapping.get(method, method)


    def _xtb_job_flags(self) -> str:
        job = self.job_combo.currentText()
        opt_level = self.xtb_opt_level_combo.currentText().strip() or "normal"
        if job == "エネルギー計算":
            return "--sp"
        if job == "構造最適化":
            flags = f"--opt {opt_level}"
            if self.xtb_hessian_after_opt_check.isChecked():
                flags += " --hess"
            return flags
        if job == "振動数計算":
            return "--hess"
        if job == "構造最適化＋振動数計算":
            return f"--opt {opt_level} --hess"
        return "--opt normal"


    def _xtb_solvent_flags(self) -> str:
        method = self.xtb_solvent_method_combo.currentText().strip()
        solvent = self.xtb_solvent_combo.currentText().strip()
        if method in {"", "なし"} or solvent in {"", "なし"}:
            return ""
        if method == "ALPB":
            return f"--alpb {solvent}"
        return f"--gbsa {solvent}"


