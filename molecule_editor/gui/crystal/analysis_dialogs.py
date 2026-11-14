from __future__ import annotations

from PySide6 import QtGui, QtWidgets


class CrystalAnalysisDialogsMixin:
    def show_crystal_powder_xrd(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("粉末XRDシミュレーション")
            layout = QtWidgets.QFormLayout(dlg)
            from molecule_editor.crystal.analysis_suite import xrd_wavelength_presets
            preset_combo = QtWidgets.QComboBox(dlg)
            presets = xrd_wavelength_presets()
            for name, value in presets.items():
                preset_combo.addItem(f"{name} ({value:.5f} Å)", float(value))
            wavelength = QtWidgets.QDoubleSpinBox(dlg)
            wavelength.setRange(0.2, 5.0)
            wavelength.setDecimals(5)
            opts_current = self._xrd_options_from_analysis_settings(mol) if hasattr(self, "_xrd_options_from_analysis_settings") else None
            wavelength.setValue(float(getattr(opts_current, "wavelength", mol.metadata.get("crystal_xrd_wavelength", 1.5406)) or 1.5406))
            preset_combo.currentIndexChanged.connect(lambda _idx: wavelength.setValue(float(preset_combo.currentData())))
            max_angle = QtWidgets.QDoubleSpinBox(dlg)
            max_angle.setRange(5.0, 170.0)
            max_angle.setDecimals(1)
            max_angle.setValue(float(getattr(opts_current, "two_theta_max", mol.metadata.get("crystal_xrd_two_theta_max", 60.0)) or 60.0))
            fwhm = QtWidgets.QDoubleSpinBox(dlg)
            fwhm.setRange(0.001, 5.0)
            fwhm.setDecimals(3)
            fwhm.setValue(float(getattr(opts_current, "fwhm", mol.metadata.get("crystal_xrd_fwhm", 0.15)) or 0.15))
            label_min = QtWidgets.QDoubleSpinBox(dlg)
            label_min.setRange(0.0, 100.0)
            label_min.setDecimals(1)
            analysis_values = self._effective_analysis_settings(mol) if hasattr(self, "_effective_analysis_settings") else {}
            label_min.setValue(float(analysis_values.get("analysis.xrd_peak_label_min_intensity", 5.0) or 5.0))
            layout.addRow("波長プリセット", preset_combo)
            layout.addRow("波長 / Å", wavelength)
            layout.addRow("2θ最大値 / deg", max_angle)
            layout.addRow("FWHM / deg", fwhm)
            layout.addRow("ピークラベル ≥ I/%", label_min)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)
            layout.addRow(buttons)
            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return
            from molecule_editor.crystal import PowderXrdOptions, compute_powder_xrd_pattern, powder_xrd_report_text
            from molecule_editor.gui.plot_widgets import PlotDialog

            opts = PowderXrdOptions(wavelength=float(wavelength.value()), two_theta_max=float(max_angle.value()), fwhm=float(fwhm.value()))
            pattern = compute_powder_xrd_pattern(mol, opts)
            setter = getattr(self, "_set_analysis_scoped_setting", None)
            if callable(setter):
                setter("analysis.xrd_wavelength", float(wavelength.value()))
                setter("analysis.xrd_two_theta_max", float(max_angle.value()))
                setter("analysis.xrd_fwhm", float(fwhm.value()))
                setter("analysis.xrd_peak_label_min_intensity", float(label_min.value()))
            from molecule_editor.crystal.analysis_suite import label_xrd_peaks
            labels = label_xrd_peaks(pattern, min_intensity=float(label_min.value()))
            mol.metadata["crystal_last_xrd_pattern"] = {k: v for k, v in pattern.items() if k != "options"}
            mol.metadata["crystal_last_xrd_peak_labels"] = [label.__dict__ for label in labels]
            points = [(float(x), float(y)) for x, y in zip(pattern.get("x") or [], pattern.get("y") or [])]
            if not points:
                self._show_text_dialog("粉末XRDシミュレーション", powder_xrd_report_text(pattern))
                return
            plot = PlotDialog(
                points,
                "粉末XRDシミュレーション",
                "2θ / deg",
                "Intensity / %",
                show_points=False,
                point_selection_enabled=False,
                parent=self,
            )
            text_button = QtWidgets.QPushButton("テキスト表示")
            text_button.clicked.connect(lambda: self._show_text_dialog("粉末XRDピーク一覧", powder_xrd_report_text(pattern)))
            layout_obj = plot.layout()
            if layout_obj is not None:
                layout_obj.addWidget(text_button)
            plot.show()
            plot.raise_()
            plot.activateWindow()


    def show_crystal_void_options_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("Void表面設定/推定")
            layout = QtWidgets.QFormLayout(dlg)
            probe = QtWidgets.QDoubleSpinBox(dlg)
            probe.setRange(0.0, 5.0)
            probe.setDecimals(2)
            void_opts_current = self._void_options_from_analysis_settings(mol) if hasattr(self, "_void_options_from_analysis_settings") else None
            probe.setValue(float(getattr(void_opts_current, "probe_radius", getattr(self.view, "crystal_void_probe_radius", 1.2))))
            grid = QtWidgets.QSpinBox(dlg)
            grid.setRange(12, 64)
            grid.setValue(int(getattr(void_opts_current, "grid_resolution", getattr(self.view, "crystal_void_grid", 28))))
            threshold = QtWidgets.QDoubleSpinBox(dlg)
            threshold.setRange(-5.0, 5.0)
            threshold.setDecimals(2)
            analysis_values = self._effective_analysis_settings(mol) if hasattr(self, "_effective_analysis_settings") else {}
            threshold.setValue(float(analysis_values.get("analysis.void_threshold", getattr(self.view, "crystal_void_threshold", 0.0)) or 0.0))
            style = QtWidgets.QComboBox(dlg)
            for value in ("surface", "mesh", "points", "transparent"):
                style.addItem(value, value)
            current_style = str(analysis_values.get("analysis.void_surface_style", getattr(self.view, "crystal_void_surface_style", "surface")) or "surface")
            idx = style.findData(current_style)
            if idx >= 0:
                style.setCurrentIndex(idx)
            layout.addRow("プローブ半径 / Å", probe)
            layout.addRow("グリッド解像度", grid)
            layout.addRow("しきい値", threshold)
            layout.addRow("表面スタイル", style)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)
            layout.addRow(buttons)
            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return
            from molecule_editor.crystal import VoidSurfaceOptions, estimate_void_fraction

            from molecule_editor.crystal.analysis_suite import VoidAnalysisParameters, build_void_parameter_state
            params = VoidAnalysisParameters(probe_radius=float(probe.value()), grid_resolution=int(grid.value()), threshold=float(threshold.value()), surface_style=str(style.currentData())).clipped()
            opts = VoidSurfaceOptions(probe_radius=params.probe_radius, grid_resolution=params.grid_resolution)
            estimate = estimate_void_fraction(mol, opts)
            state = build_void_parameter_state(estimate, params)
            setter = getattr(self, "_set_analysis_scoped_setting", None)
            if callable(setter):
                setter("analysis.void_probe_radius", float(probe.value()))
                setter("analysis.void_grid", int(grid.value()))
                setter("analysis.void_threshold", float(threshold.value()))
                setter("analysis.void_surface_style", str(style.currentData()))
            mol.metadata["crystal_last_void_estimate"] = dict(estimate)
            mol.metadata["crystal_last_void_state"] = dict(state)
            self.view.set_crystal_void_visible(True, probe_radius=float(probe.value()), grid=int(grid.value()), threshold=float(threshold.value()), surface_style=str(style.currentData()))
            lines = ["Void surface settings", "=" * 32, f"Probe radius: {probe.value():.2f} Å", f"Grid: {grid.value()}", f"Threshold: {threshold.value():.2f}", f"Style: {style.currentData()}", ""]
            if estimate.get("available"):
                lines.append(f"Void fraction estimate: {100.0 * float(estimate.get('void_fraction', 0.0)):.2f}%")
                lines.append(f"Void voxels: {estimate.get('void_voxels')} / {estimate.get('total_voxels')}")
            else:
                lines.append(str(estimate.get("message", "Void estimate unavailable.")))
            self._show_text_dialog("Void表面設定/推定", "\n".join(lines))
            self._sync_crystal_actions(mol)


    def show_crystal_packing_comparison(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            candidates = [m for m in getattr(self, "molecules", []) if m is not mol and getattr(m, "atoms", None)]
            if not candidates:
                QtWidgets.QMessageBox.information(self, "Packing比較", "比較対象の別分子/結晶を開いてください。")
                return
            names = [m.name or f"Molecule {i+1}" for i, m in enumerate(candidates)]
            name, ok = QtWidgets.QInputDialog.getItem(self, "Packing比較", "比較対象", names, 0, False)
            if not ok:
                return
            target = candidates[names.index(name)]
            from molecule_editor.crystal import analyze_interactions, compare_packing_similarity, packing_similarity_report

            result = compare_packing_similarity(
                mol,
                target,
                reference_interactions=mol.metadata.get("crystal_last_interactions") or analyze_interactions(mol),
                mobile_interactions=target.metadata.get("crystal_last_interactions") or analyze_interactions(target) if target.metadata.get("crystal_view") else (),
            )
            mol.metadata["crystal_last_packing_comparison"] = result.as_dict()
            self._show_text_dialog("Packing比較", packing_similarity_report(result))


    def _show_text_dialog(self, title: str, text: str) -> None:
            dialog = QtWidgets.QDialog(self)
            from molecule_editor.gui.app_icon import apply_app_icon

            apply_app_icon(dialog)
            dialog.setWindowTitle(title)
            layout = QtWidgets.QVBoxLayout(dialog)
            edit = QtWidgets.QPlainTextEdit()
            edit.setReadOnly(True)
            font = QtGui.QFont("Cascadia Mono", 10)
            font.setStyleHint(QtGui.QFont.StyleHint.Monospace)
            font.setFixedPitch(True)
            edit.setFont(font)
            edit.setPlainText(text or "表示できるデータがありません。")
            layout.addWidget(edit, 1)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            dialog.resize(680, 520)
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()


