from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from molecule_editor.gui.message_boxes import safe_warning

from molecule_editor.core.molecule_io import molecule_summary_text


class CrystalPackingDialogsMixin:
    def show_crystal_packing_display_dialog(self, checked: bool | None = None) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            self._set_packing_action_checked(False)
            return
        if checked is False or (checked is None and str(mol.metadata.get("crystal_display_mode") or "") == "packing_custom"):
            self._restore_asymmetric_after_packing(mol)
            return
        counts = mol.metadata.get("crystal_packing_counts") or (1, 1, 1)
        try:
            current = [int(counts[0]), int(counts[1]), int(counts[2])]
        except Exception:
            current = [1, 1, 1]
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("パッキング表示")
        layout = QtWidgets.QFormLayout(dlg)
        spins = []
        for label, value in (("a軸方向の単位格子数", current[0]), ("b軸方向の単位格子数", current[1]), ("c軸方向の単位格子数", current[2])):
            spin = QtWidgets.QSpinBox(dlg)
            spin.setRange(1, 8)
            spin.setValue(max(1, min(8, int(value))))
            layout.addRow(label, spin)
            spins.append(spin)
        raw_box = QtWidgets.QCheckBox("ASU対称展開（単位格子内へ折り返さず、分子補完もしない）", dlg)
        raw_box.setChecked(bool(mol.metadata.get("crystal_raw_symmetry_expansion", False)))
        layout.addRow("展開方式", raw_box)
        note = QtWidgets.QLabel(
            "通常方式は分子が切れにくいようにASU内の共有結合成分を補正します。"
            "ASU対称展開では、ASU全体へ対称操作とcell shiftだけを適用し、特殊位置の重複原子だけを削除します。",
            dlg,
        )
        note.setWordWrap(True)
        layout.addRow(note)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addRow(buttons)
        if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            self._sync_crystal_actions(mol)
            return
        a, b, c = (int(spin.value()) for spin in spins)
        try:
            from molecule_editor.gui.main_window_crystal_settings import _range_from_counts

            mode = "asu_symmetry_packing_custom" if raw_box.isChecked() else "packing_custom"
            values = self._crystal_values_for_mode(mode, _range_from_counts(a, b, c)) if hasattr(self, "_crystal_values_for_mode") else {}
            if hasattr(self, "_write_crystal_values_for_active_scope"):
                self._write_crystal_values_for_active_scope(mol, values)
            if raw_box.isChecked():
                from molecule_editor.crystal import apply_raw_asu_symmetry_packing_to_molecule

                apply_raw_asu_symmetry_packing_to_molecule(mol, a, b, c)
            else:
                from molecule_editor.crystal import apply_crystal_packing_to_molecule

                apply_crystal_packing_to_molecule(mol, a, b, c)
        except Exception as exc:
            self._sync_crystal_actions(mol)
            safe_warning(self, "パッキング表示エラー", str(exc))
            return
        prefix = "ASU対称展開 Packing" if raw_box.isChecked() else "Packing"
        self._refresh_after_crystal_view_mutation(mol, f"{prefix} {a}x{b}x{c}: {len(mol.atoms)} 原子を表示しました", reset_camera=True)

    def _restore_asymmetric_after_packing(self, mol) -> None:  # noqa: ANN001
        counts = mol.metadata.get("crystal_packing_counts")
        try:
            if hasattr(self, "_write_crystal_values_for_active_scope") and hasattr(self, "_crystal_values_for_mode"):
                self._write_crystal_values_for_active_scope(mol, self._crystal_values_for_mode("asymmetric"))
            from molecule_editor.crystal import apply_crystal_view_to_molecule

            apply_crystal_view_to_molecule(mol, "asymmetric")
            if counts is not None:
                mol.metadata["crystal_packing_counts"] = counts
        except Exception as exc:
            self._sync_crystal_actions(mol)
            safe_warning(self, "パッキング表示エラー", str(exc))
            return
        self._refresh_after_crystal_view_mutation(mol, "パッキング表示をOFFにし、非対称単位表示に戻しました", reset_camera=True)


    def apply_crystal_packing_preset(self, preset_id: str) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        try:
            from molecule_editor.crystal import apply_packing_preset_to_molecule

            apply_packing_preset_to_molecule(mol, preset_id)
        except Exception as exc:
            safe_warning(self, "Packingプリセット エラー", str(exc))
            return
        self._refresh_after_crystal_view_mutation(
            mol,
            f"Packingプリセット {preset_id} を適用しました（{len(mol.atoms)} 原子）",
            reset_camera=True,
        )

    def show_crystal_shell_grow_dialog(self) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        selected = [int(i) for i in getattr(self.view, "selected_atoms", []) if 0 <= int(i) < len(mol.atoms)]
        if not selected:
            safe_warning(self, "シェル展開", "シェル展開の中心になる分子の原子を選択してください。")
            return
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("シェル展開")
        layout = QtWidgets.QFormLayout(dlg)
        shell_spin = QtWidgets.QSpinBox(dlg)
        shell_spin.setRange(1, 8)
        shell_spin.setValue(int(mol.metadata.get("crystal_shell_grow_shells", 1) or 1))
        layout.addRow("シェル数", shell_spin)
        radius_spin = QtWidgets.QDoubleSpinBox(dlg)
        radius_spin.setRange(0.1, 50.0)
        radius_spin.setDecimals(1)
        radius_spin.setValue(float(mol.metadata.get("crystal_shell_grow_radius", 4.0) or 4.0))
        layout.addRow("1 shell あたりの半径 / Å", radius_spin)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addRow(buttons)
        if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        try:
            from molecule_editor.crystal import apply_shell_grown_packing_to_molecule

            apply_shell_grown_packing_to_molecule(
                mol,
                selected,
                shells=int(shell_spin.value()),
                shell_radius=float(radius_spin.value()),
            )
        except Exception as exc:
            safe_warning(self, "シェル展開エラー", str(exc))
            return
        self._refresh_after_crystal_view_mutation(
            mol,
            f"シェル展開 {int(shell_spin.value())}層を表示しました（{len(mol.atoms)} 原子）",
            reset_camera=True,
        )

    def save_current_crystal_packing_state(self) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        try:
            from molecule_editor.crystal import capture_packing_state

            state = capture_packing_state(mol)
        except Exception as exc:
            safe_warning(self, "Packing状態", str(exc))
            return
        self.statusBar().showMessage(f"Packing状態を保存しました: {state.display_mode}", 3000)

    def restore_current_crystal_packing_state(self) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        try:
            from molecule_editor.crystal import restore_packing_state

            state = restore_packing_state(mol)
        except Exception as exc:
            safe_warning(self, "Packing状態", str(exc))
            return
        self._refresh_after_crystal_view_mutation(mol, f"Packing状態を復元しました: {state.display_mode}", reset_camera=True)

    def view_crystal_along_axis(self, axis: str) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        try:
            from molecule_editor.crystal import apply_view_along_axis_to_camera

            camera = self.view.renderer.GetActiveCamera() if getattr(self.view, "renderer", None) is not None else None
            if camera is None:
                from molecule_editor.crystal import store_view_along_axis

                plan = store_view_along_axis(mol, axis)
            else:
                plan = apply_view_along_axis_to_camera(camera, mol, axis)
                try:
                    self.view.renderer.ResetCameraClippingRange()
                    self.view._render(source="view_crystal_along_axis")
                except Exception:
                    pass
        except Exception as exc:
            safe_warning(self, "軸方向表示", str(exc))
            return
        self.statusBar().showMessage(f"{plan.label} に視点を変更しました", 3000)

    def _set_packing_action_checked(self, checked: bool) -> None:
        action = getattr(self, "crystal_packing_display_action", None)
        if action is None:
            return
        blocker = QtCore.QSignalBlocker(action)
        try:
            action.setChecked(bool(checked))
        finally:
            del blocker
