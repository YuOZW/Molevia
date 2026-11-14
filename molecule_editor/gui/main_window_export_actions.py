from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtWidgets

from molecule_editor.config.constants import EXPORT_IMAGE_SCALE_DEFAULT, EXPORT_IMAGE_SCALE_MAX
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.file_dialogs import get_save_file_name


class ExportActionsMixin:
    def apply_visual_preset(self, preset: str) -> None:
            """Apply a named visual preset without changing molecular data."""
            from molecule_editor.core.visual_presets import get_visual_preset

            visual = get_visual_preset(preset)
            if visual is None:
                return

            self._set_display_mode(visual.display_mode)
            self._set_color_mode(visual.color_mode)
            self._set_style_mode(visual.style_mode)
            self._set_bond_order_display_mode(visual.bond_order_display_mode)
            self._set_atom_label_mode(visual.atom_label_mode)
            self._set_outline_emphasis_enabled(visual.outline_emphasis)
            if self.axes_action.isChecked() != visual.axes_visible:
                self.axes_action.setChecked(visual.axes_visible)
            self.view.set_axes_visible(visual.axes_visible)
            try:
                self.view.renderer.SetBackground(*visual.background_rgb)
                self.view._render()
            except Exception:
                pass

            mol = self.view.molecule
            if visual.preset_id == "mercury" and mol is not None and self._document_capabilities(mol).crystal_tools_enabled:
                self.crystal_cell_frame_action.setChecked(True)
                self.view.set_crystal_cell_visible(True)
                if hasattr(self, "crystal_color_by_molecule_action"):
                    self.crystal_color_by_molecule_action.setChecked(True)
            self.statusBar().showMessage(f"表示プリセットを適用しました: {visual.label}", 3000)

    def _write_text_export(self, title: str, default_name: str, text: str, file_filter: str = "Text (*.txt);;すべてのファイル (*.*)") -> None:
            path, _ = get_save_file_name(
                self,
                title=title,
                suggested_name=default_name,
                file_filter=file_filter,
            )
            if not path:
                return
            try:
                Path(path).write_text(text, encoding="utf-8")
            except Exception as exc:
                QtWidgets.QMessageBox.critical(self, "書き出しエラー", str(exc))
                return
            self.statusBar().showMessage(f"書き出しました: {path}", 5000)

    def export_current_report(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            default = f"{Path(mol.name).stem or 'molevia'}_report.txt"
            from molecule_editor.core.ux_exports import molecule_report_text

            self._write_text_export("レポートを書き出し", default, molecule_report_text(mol))

    def export_atoms_csv(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            default = f"{Path(mol.name).stem or 'molevia'}_atoms.csv"
            from molecule_editor.core.ux_exports import atoms_csv_text

            self._write_text_export("原子表CSVを書き出し", default, atoms_csv_text(mol), "CSV (*.csv);;すべてのファイル (*.*)")

    def export_bonds_csv(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            default = f"{Path(mol.name).stem or 'molevia'}_bonds.csv"
            from molecule_editor.core.ux_exports import bonds_csv_text

            self._write_text_export("結合表CSVを書き出し", default, bonds_csv_text(mol), "CSV (*.csv);;すべてのファイル (*.*)")

    def export_selected_measurements_csv(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            default = f"{Path(mol.name).stem or 'molevia'}_selected_measurement.csv"
            from molecule_editor.core.ux_exports import selected_measurements_csv_text

            self._write_text_export(
                "選択測定CSVを書き出し",
                default,
                selected_measurements_csv_text(mol, getattr(self.view, "selected_atoms", [])),
                "CSV (*.csv);;すべてのファイル (*.*)",
            )

    def export_crystal_interactions_csv(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            interactions = mol.metadata.get("crystal_last_interactions")
            if not interactions:
                try:
                    from molecule_editor.crystal import analyze_interactions

                    interactions = analyze_interactions(mol)
                    custom = mol.metadata.get("crystal_custom_contacts") or []
                    if custom:
                        interactions = list(interactions) + [dict(item) for item in custom]
                    mol.metadata["crystal_last_interactions"] = interactions
                except Exception as exc:
                    QtWidgets.QMessageBox.critical(self, "相互作用解析エラー", str(exc))
                    return
            default = f"{Path(mol.name).stem or 'crystal'}_interactions.csv"
            from molecule_editor.core.ux_exports import crystal_interactions_csv_text

            self._write_text_export(
                "結晶相互作用CSVを書き出し",
                default,
                crystal_interactions_csv_text(interactions or []),
                "CSV (*.csv);;すべてのファイル (*.*)",
            )

    def export_overlay_rmsd_csv(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            default = f"{Path(mol.name).stem or 'overlay'}_rmsd.csv"
            from molecule_editor.core.ux_exports import overlay_rmsd_csv_text

            self._write_text_export("重ね合わせRMSD CSVを書き出し", default, overlay_rmsd_csv_text(mol), "CSV (*.csv);;すべてのファイル (*.*)")

    def export_rotation_frames_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            dialog = QtWidgets.QDialog(self)
            apply_app_icon(dialog)
            dialog.setWindowTitle("回転フレームを書き出し")
            layout = QtWidgets.QFormLayout(dialog)
            dir_edit = QtWidgets.QLineEdit(str(Path.home() / "molevia_frames"))
            browse = QtWidgets.QPushButton("参照...")
            row = QtWidgets.QHBoxLayout()
            row.addWidget(dir_edit, 1)
            row.addWidget(browse)
            layout.addRow("保存フォルダ", row)
            frame_spin = QtWidgets.QSpinBox()
            frame_spin.setRange(4, 720)
            output_defaults = getattr(getattr(self, "preferences", None), "visual_output", None)
            frame_spin.setValue(int(getattr(output_defaults, "rotation_frame_count", 36)))
            layout.addRow("フレーム数", frame_spin)
            scale_spin = QtWidgets.QSpinBox()
            scale_spin.setRange(1, EXPORT_IMAGE_SCALE_MAX)
            scale_spin.setValue(int(getattr(output_defaults, "image_scale", EXPORT_IMAGE_SCALE_DEFAULT)))
            scale_spin.setSuffix(" 倍")
            layout.addRow("出力倍率", scale_spin)
            transparent_box = QtWidgets.QCheckBox("背景を透明にする")
            transparent_box.setChecked(bool(getattr(output_defaults, "transparent_background", False)))
            layout.addRow("透過背景", transparent_box)
            prefix_edit = QtWidgets.QLineEdit(str(getattr(output_defaults, "rotation_prefix", "frame") or "frame"))
            layout.addRow("ファイル名接頭辞", prefix_edit)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addRow(buttons)

            def browse_dir() -> None:
                directory = QtWidgets.QFileDialog.getExistingDirectory(dialog, "保存フォルダを選択", dir_edit.text())
                if directory:
                    dir_edit.setText(directory)

            browse.clicked.connect(browse_dir)
            if dialog.exec() != QtWidgets.QDialog.Accepted:
                return
            directory = Path(dir_edit.text()).expanduser()
            try:
                directory.mkdir(parents=True, exist_ok=True)
            except Exception as exc:
                QtWidgets.QMessageBox.critical(self, "書き出しエラー", str(exc))
                return

            camera = self.view.renderer.GetActiveCamera() if getattr(self.view, "renderer", None) is not None else None
            if camera is None:
                return
            old_position = camera.GetPosition()
            old_focal = camera.GetFocalPoint()
            old_up = camera.GetViewUp()
            old_parallel_scale = camera.GetParallelScale()
            old_clipping = camera.GetClippingRange()
            from molecule_editor.core.export_plans import RotationFramePlan

            plan = RotationFramePlan(
                directory=directory,
                prefix=prefix_edit.text() or "frame",
                frames=int(frame_spin.value()),
                scale=int(scale_spin.value()),
                transparent=bool(transparent_box.isChecked()),
            )
            frames = int(plan.frames)
            progress = QtWidgets.QProgressDialog("回転フレームを書き出しています...", "中止", 0, frames, self)
            progress.setWindowModality(QtCore.Qt.WindowModal)
            progress.setMinimumDuration(0)
            try:
                for idx in range(frames):
                    if progress.wasCanceled():
                        break
                    camera.SetPosition(*old_position)
                    camera.SetFocalPoint(*old_focal)
                    camera.SetViewUp(*old_up)
                    camera.SetParallelScale(old_parallel_scale)
                    camera.SetClippingRange(*old_clipping)
                    camera.Azimuth(plan.azimuths()[idx])
                    self.view.renderer.ResetCameraClippingRange()
                    self.view.save_png(
                        str(plan.frame_paths()[idx]),
                        transparent=plan.transparent,
                        scale=plan.scale,
                    )
                    progress.setValue(idx + 1)
                    QtWidgets.QApplication.processEvents()
            except Exception as exc:
                QtWidgets.QMessageBox.critical(self, "回転フレーム書き出しエラー", str(exc))
                return
            finally:
                camera.SetPosition(*old_position)
                camera.SetFocalPoint(*old_focal)
                camera.SetViewUp(*old_up)
                camera.SetParallelScale(old_parallel_scale)
                camera.SetClippingRange(*old_clipping)
                self.view._render()
                progress.close()
            self.statusBar().showMessage(f"回転フレームを書き出しました: {directory}", 5000)

    def export_publication_crystal_figure_to_path(self, path: str | Path, settings=None):
            """Write a publication-oriented crystal figure without opening dialogs.

            This helper is intentionally testable: callers can pass explicit
            settings and a path, while the interactive action below only
            collects those values from Qt widgets.
            """
            mol = self.view.molecule
            if mol is None:
                return None
            from molecule_editor.crystal.publication_export import (
                CrystalFigureExportSettings,
                build_publication_crystal_figure_plan,
                export_publication_crystal_png,
                write_publication_crystal_svg,
            )

            opts = settings if isinstance(settings, CrystalFigureExportSettings) else CrystalFigureExportSettings.from_dict(settings)
            target = Path(path)
            if target.suffix.lower() == ".svg":
                plan = build_publication_crystal_figure_plan(mol, target, opts)
                write_publication_crystal_svg(target, plan)
                self.statusBar().showMessage(f"結晶図SVGを書き出しました: {target}", 5000)
                return plan
            if not target.suffix:
                target = target.with_suffix(".png")
            plan = export_publication_crystal_png(self.view, mol, target, opts)
            self.statusBar().showMessage(f"結晶図PNGを書き出しました: {target}", 5000)
            return plan

    def export_publication_crystal_figure_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            try:
                caps = self._document_capabilities(mol)
                if not caps.crystal_tools_enabled:
                    from molecule_editor.gui.message_boxes import safe_warning

                    safe_warning(self, "結晶図を書き出し", "結晶構造を選択してください。")
                    return
            except Exception:
                pass
            default_name = f"{Path(mol.name).stem or 'crystal'}_publication.png"
            path, selected_filter = get_save_file_name(
                self,
                title="結晶図を書き出し",
                suggested_name=default_name,
                file_filter="PNG画像 (*.png);;SVG (*.svg)",
            )
            if not path:
                return
            suffix = Path(path).suffix.lower()
            if not suffix:
                path += ".svg" if "SVG" in selected_filter else ".png"
                suffix = Path(path).suffix.lower()

            from molecule_editor.crystal.publication_export import CrystalFigureExportSettings
            from molecule_editor.gui.message_boxes import safe_warning

            dialog = QtWidgets.QDialog(self)
            apply_app_icon(dialog)
            dialog.setWindowTitle("結晶図書き出し設定")
            layout = QtWidgets.QFormLayout(dialog)

            output_defaults = getattr(getattr(self, "preferences", None), "visual_output", None)
            scale_spin = QtWidgets.QSpinBox()
            scale_spin.setRange(1, EXPORT_IMAGE_SCALE_MAX)
            scale_spin.setValue(int(getattr(output_defaults, "image_scale", 4)))
            scale_spin.setSuffix(" 倍")
            layout.addRow("高解像度倍率", scale_spin)

            transparent_check = QtWidgets.QCheckBox("背景を透明にする")
            transparent_check.setChecked(bool(getattr(output_defaults, "transparent_background", True)) and suffix == ".png")
            transparent_check.setEnabled(suffix == ".png")
            layout.addRow("透過背景", transparent_check)

            axis_combo = QtWidgets.QComboBox()
            axis_combo.addItem("現在の視点", "")
            axis_combo.addItem("a 軸方向", "a")
            axis_combo.addItem("b 軸方向", "b")
            axis_combo.addItem("c 軸方向", "c")
            axis_combo.setCurrentIndex(3)
            layout.addRow("表示方向", axis_combo)

            packing_combo = QtWidgets.QComboBox()
            for value, label in [("unit_cell", "単位胞"), ("packing_3x3x3", "Packing 3x3x3"), ("selected_molecule_around", "選択分子の周囲")]:
                packing_combo.addItem(label, value)
            layout.addRow("Packingプリセット", packing_combo)

            cell_combo = QtWidgets.QComboBox()
            for value, label in [("thin_black", "細い黒線"), ("publication_box", "論文図用ボックス"), ("hidden", "非表示")]:
                cell_combo.addItem(label, value)
            layout.addRow("単位胞フレーム", cell_combo)

            atom_label_combo = QtWidgets.QComboBox()
            for value, label in [("none", "なし"), ("element", "元素"), ("element_index", "元素 + インデックス")]:
                atom_label_combo.addItem(label, value)
            atom_label_combo.setCurrentIndex(2)
            layout.addRow("原子ラベル", atom_label_combo)

            contact_label_combo = QtWidgets.QComboBox()
            for value, label in [("none", "なし"), ("distance", "距離"), ("distance_angle_symmetry", "距離 + 角度 + 対称操作")]:
                contact_label_combo.addItem(label, value)
            contact_label_combo.setCurrentIndex(2)
            layout.addRow("接触ラベル", contact_label_combo)

            ellipsoid_combo = QtWidgets.QComboBox()
            for value, label in [("translucent", "半透明"), ("wireframe", "ワイヤーフレーム"), ("solid", "ソリッド")]:
                ellipsoid_combo.addItem(label, value)
            layout.addRow("熱振動楕円体", ellipsoid_combo)

            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addRow(buttons)
            if dialog.exec() != QtWidgets.QDialog.Accepted:
                return

            settings = CrystalFigureExportSettings(
                scale=int(scale_spin.value()),
                transparent_background=bool(transparent_check.isChecked()),
                file_format="svg" if suffix == ".svg" else "png",
                view_axis=axis_combo.currentData() or None,
                cell_frame_style=str(cell_combo.currentData()),
                atom_label_style=str(atom_label_combo.currentData()),
                contact_label_style=str(contact_label_combo.currentData()),
                ellipsoid_style=str(ellipsoid_combo.currentData()),
                packing_diagram_preset=str(packing_combo.currentData()),
            )
            try:
                self.export_publication_crystal_figure_to_path(path, settings)
            except Exception as exc:
                safe_warning(self, "結晶図書き出しエラー", str(exc))

    def save_image_dialog(self) -> None:
            path, selected_filter = get_save_file_name(
                self,
                title="画像として保存",
                suggested_name="molecule.png",
                file_filter="PNG画像 (*.png);;JPEG画像 (*.jpg *.jpeg);;Bitmap画像 (*.bmp)",
            )
            if not path:
                return
            suffix = Path(path).suffix.lower()
            if not suffix:
                if "JPEG" in selected_filter:
                    path += ".jpg"
                    suffix = ".jpg"
                elif "Bitmap" in selected_filter:
                    path += ".bmp"
                    suffix = ".bmp"
                else:
                    path += ".png"
                    suffix = ".png"

            dialog = QtWidgets.QDialog(self)
            apply_app_icon(dialog)
            dialog.setWindowTitle("画像保存設定")
            layout = QtWidgets.QFormLayout(dialog)
            output_defaults = getattr(getattr(self, "preferences", None), "visual_output", None)
            transparent_check = QtWidgets.QCheckBox("背景を透明にする")
            transparent_check.setChecked(bool(getattr(output_defaults, "transparent_background", False)) and suffix == ".png")
            transparent_check.setEnabled(suffix == ".png")
            transparent_check.setToolTip("透明背景はPNG保存時のみ有効です。")
            layout.addRow("透過背景", transparent_check)
            scale_spin = QtWidgets.QSpinBox()
            scale_spin.setRange(1, EXPORT_IMAGE_SCALE_MAX)
            scale_spin.setValue(int(getattr(output_defaults, "image_scale", EXPORT_IMAGE_SCALE_DEFAULT)))
            scale_spin.setSuffix(" 倍")
            layout.addRow("出力倍率", scale_spin)
            hint = QtWidgets.QLabel("倍率を上げるとスーパーサンプリングにより高画質になります。JPEG/BMPでは透明背景は無効です。")
            hint.setWordWrap(True)
            layout.addRow(hint)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addRow(buttons)
            if dialog.exec() != QtWidgets.QDialog.Accepted:
                return

            transparent = transparent_check.isChecked() and suffix == ".png"
            scale = int(scale_spin.value())
            try:
                if suffix == ".png":
                    self.view.save_png(path, transparent=transparent, scale=scale)
                else:
                    qimage = self.view.capture_qimage(transparent=False, scale=scale)
                    if not qimage.save(path):
                        raise RuntimeError(f"Failed to save image: {path}")
            except Exception as exc:
                QtWidgets.QMessageBox.critical(self, "画像保存エラー", str(exc))
                return
            self.statusBar().showMessage(f"画像を保存しました: {path}", 5000)
