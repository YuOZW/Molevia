from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from molecule_editor.gui.message_boxes import safe_warning

from molecule_editor.core.molecule_io import molecule_summary_text
from molecule_editor.core.models import Molecule


def _frame_crystal_axis_view(view, mol: Molecule) -> None:
    state = mol.metadata.get("crystal_figure_state") or {}
    if state.get("show_crystal_axes") and view.crystal_cell_visible:
        view.renderer.ResetCamera()
        view._update_zoom_limits()
    else:
        view.renderer.ResetCameraClippingRange()
    mol.metadata["view_camera_state"] = view.camera_state()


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
        fractional_box = QtWidgets.QCheckBox("分率座標の範囲と包含規則を指定する", dlg)
        fractional_box.setObjectName("crystal_fractional_packing_enabled")
        fractional_box.setChecked(mol.metadata.get("crystal_display_mode") == "packing_fractional")
        layout.addRow(fractional_box)
        limits = mol.metadata.get("crystal_fractional_bounds") or ((0, 1),) * 3
        bound_spins = []
        for axis, bounds in zip("abc", limits):
            row = QtWidgets.QWidget(dlg)
            row_layout = QtWidgets.QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            fields = []
            for suffix, value in zip(("min", "max"), bounds):
                field = QtWidgets.QDoubleSpinBox(row)
                field.setObjectName(f"crystal_fractional_{axis}_{suffix}")
                field.setRange(-1000, 1000)
                field.setDecimals(5)
                field.setValue(float(value))
                row_layout.addWidget(field)
                fields.append(field)
            layout.addRow(f"{axis} の最小値・最大値", row)
            bound_spins.append(fields)
        inclusion = QtWidgets.QComboBox(dlg)
        inclusion.setObjectName("crystal_packing_inclusion")
        for label, key in (("重心が範囲内の完全分子", "centroid"), ("いずれかの原子が範囲内の完全分子", "any"), ("全原子が範囲内の完全分子", "all"), ("範囲内の原子", "atoms")):
            inclusion.addItem(label, key)
        inclusion.setCurrentIndex(max(0, inclusion.findData(mol.metadata.get("crystal_packing_inclusion", "centroid"))))
        layout.addRow("包含規則", inclusion)

        def sync_fractional_controls(checked):
            raw_box.setEnabled(not checked)
            for spin in spins:
                spin.setEnabled(not checked)
            for fields in bound_spins:
                for field in fields:
                    field.setEnabled(checked)
            inclusion.setEnabled(checked)

        fractional_box.toggled.connect(sync_fractional_controls)
        sync_fractional_controls(fractional_box.isChecked())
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
            if fractional_box.isChecked():
                from molecule_editor.gui.crystal_packing_jobs import start_crystal_packing_job

                bounds = [(fields[0].value(), fields[1].value()) for fields in bound_spins]
                start_crystal_packing_job(self, mol, bounds, inclusion=str(inclusion.currentData()))
                return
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
                self.view.camera_projection_mode = "Orthographic"
                if hasattr(self, "_sync_camera_projection_controls"):
                    self._sync_camera_projection_controls()
                try:
                    _frame_crystal_axis_view(self.view, mol)
                    self.view._render(source="view_crystal_along_axis")
                except Exception:
                    pass
        except Exception as exc:
            safe_warning(self, "軸方向表示", str(exc))
            return
        self.statusBar().showMessage(f"{plan.label} に視点を変更しました", 3000)

    def show_crystallographic_view_dialog(self) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        previous = mol.metadata.get("crystal_view_axis_plan") or {}
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("結晶方向・面法線から表示")
        layout = QtWidgets.QFormLayout(dialog)
        mode = QtWidgets.QComboBox(dialog)
        mode.setObjectName("crystal_view_direction_mode")
        mode.addItem("直接格子方向 [uvw]", "direct")
        mode.addItem("逆格子の面法線 (hkl)", "reciprocal")
        mode.setCurrentIndex(max(0, mode.findData(previous.get("direction_mode", "direct"))))
        layout.addRow("方向の種類", mode)
        fields = []
        for index, value in enumerate(previous.get("indices", (1, 0, 0))):
            field = QtWidgets.QSpinBox(dialog)
            field.setObjectName(f"crystal_view_index_{index}")
            field.setRange(-99, 99)
            field.setValue(int(value))
            fields.append(field)
            layout.addRow(("u / h", "v / k", "w / l")[index], field)
        side = QtWidgets.QComboBox(dialog)
        side.setObjectName("crystal_view_camera_side")
        side.addItem("+側から原点へ", 1)
        side.addItem("−側から原点へ", -1)
        side.setCurrentIndex(max(0, side.findData(previous.get("camera_side", 1))))
        layout.addRow("視線", side)
        layout.addRow(QtWidgets.QLabel("正投影で表示します。分子の座標は保持します。", dialog))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        try:
            from molecule_editor.crystal.packing_workflow import apply_crystallographic_view_to_camera

            camera = self.view.renderer.GetActiveCamera()
            plan = apply_crystallographic_view_to_camera(camera, mol, [field.value() for field in fields],
                                                         mode=str(mode.currentData()), side=int(side.currentData()))
            self.view.camera_projection_mode = "Orthographic"
            _frame_crystal_axis_view(self.view, mol)
            if hasattr(self, "_sync_camera_projection_controls"):
                self._sync_camera_projection_controls()
            self.view._render(source="crystallographic_view")
        except ValueError as exc:
            safe_warning(self, "結晶方向の表示", str(exc))
            return
        self.statusBar().showMessage(plan.label, 4000)

    def _set_packing_action_checked(self, checked: bool) -> None:
        action = getattr(self, "crystal_packing_display_action", None)
        if action is None:
            return
        blocker = QtCore.QSignalBlocker(action)
        try:
            action.setChecked(bool(checked))
        finally:
            del blocker
