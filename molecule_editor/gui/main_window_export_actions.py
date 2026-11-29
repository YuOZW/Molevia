from __future__ import annotations

from copy import copy
from dataclasses import replace
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.config.constants import CRYSTAL_SCENE_FILTER, CRYSTAL_SCENE_SUFFIX, EXPORT_IMAGE_SCALE_DEFAULT, EXPORT_IMAGE_SCALE_MAX
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.file_dialogs import get_save_file_name


_SCENE_VISUAL_SETTINGS = (
    "display_mode", "color_mode", "style_mode", "bond_order_display_mode",
    "atom_label_mode", "outline_emphasis_enabled",
)
_SCENE_OVERLAY_SWITCHES = (
    "cell_visible", "hbond_visible", "short_contact_visible", "halogen_visible",
    "pi_visible", "ch_pi_visible", "ellipsoid_visible", "custom_contact_visible",
)


def _crystal_figure_image_notes(image: QtGui.QImage) -> str:
    notes = []
    if image.text("Molevia translucency") == "VTK fallback blending":
        notes.append("透明面は代替ブレンドで描画しました。")
    substitutions = image.text("Molevia font substitutions")
    if substitutions:
        notes.append(f"一部の文字が代替記号になります。{substitutions}")
    overlaps = image.text("Molevia overlapping labels")
    if overlaps:
        notes.append(f"一部の文字が重なります。{overlaps}")
    return "\n".join(notes)


class ExportActionsMixin:
    @staticmethod
    def _choose_export_directory(parent, title: str, initial: str = "") -> str:
        return QtWidgets.QFileDialog.getExistingDirectory(parent, title, initial)

    def _warn_metadata_loss_for_save(self, mol, path: str) -> None:
        from molecule_editor.core.property_editors import metadata_loss_warnings_for_format
        from molecule_editor.gui.message_boxes import safe_warning

        warnings = metadata_loss_warnings_for_format(mol, Path(path).suffix.lower().lstrip("."))
        if warnings:
            safe_warning(self, "保存時の注釈", "\n".join(warnings))

    def _can_save_crystal_scene(self, mol) -> bool:
        return bool(mol is not None and (self._is_crystal_molecule(mol)
            or mol.metadata.get("editable_copy_of_document_kind") == "crystal"
            or mol.metadata.get("crystal_scene_path")))

    def _view_settings_for_crystal_scene(self) -> dict[str, object]:
        view = self.view
        return {
            "visual": {key: getattr(view, key) for key in _SCENE_VISUAL_SETTINGS},
            "overlays": {key: bool(getattr(view, f"crystal_{key}")) for key in _SCENE_OVERLAY_SWITCHES},
            "ellipsoid_probability": int(view.crystal_ellipsoid_probability),
            "ellipsoid_style": str(view.crystal_ellipsoid_style),
            "custom_contacts": list(view.crystal_custom_contacts),
            "axes_visible": bool(view.axes_visible),
            "background_rgb": tuple(view.renderer.GetBackground()),
        }

    def _apply_captured_crystal_scene_view(self, state: dict[str, object]) -> None:
        visual = state.get("visual")
        if isinstance(visual, dict):
            for key in _SCENE_VISUAL_SETTINGS:
                if key in visual and isinstance(visual[key], (str, bool)):
                    self._apply_visual_setting_to_view(f"visual.{key}", visual[key])
        overlays = state.get("overlays")
        if isinstance(overlays, dict):
            for key in _SCENE_OVERLAY_SWITCHES:
                if isinstance(overlays.get(key), bool):
                    setattr(self.view, f"crystal_{key}", overlays[key])
        probability = state.get("ellipsoid_probability")
        if type(probability) is int and 10 <= probability <= 99:
            self.view.crystal_ellipsoid_probability = probability
        style = state.get("ellipsoid_style")
        if style in ("solid", "translucent", "wireframe", "ortep"):
            self.view.crystal_ellipsoid_style = style
        contacts = state.get("custom_contacts")
        if isinstance(contacts, list):
            self.view.crystal_custom_contacts = [row for row in contacts if isinstance(row, dict)]
        axes = state.get("axes_visible")
        if isinstance(axes, bool) and axes != self.view.axes_visible:
            with QtCore.QSignalBlocker(self.axes_action):
                self.axes_action.setChecked(axes)
            self.view.set_axes_visible(axes)
        background = state.get("background_rgb")
        if isinstance(background, (list, tuple)) and len(background) == 3 and all(isinstance(channel, (int, float)) and 0 <= channel <= 1 for channel in background):
            self.view.renderer.SetBackground(*background)

    def _crystal_scene_state_for_switch(self, current, target):
        current_is_scene = bool(current is not None and current.metadata.get("crystal_scene_path"))
        restore_scene = bool(target.metadata.get("crystal_scene_path"))
        switching = current is not target
        if switching and current_is_scene:
            current.metadata["crystal_scene_camera"] = self.view.camera_state()
            current.metadata["crystal_scene_view"] = self._view_settings_for_crystal_scene()
        scene_view = target.metadata.get("crystal_scene_view") if restore_scene and switching else None
        scene_camera = None
        if restore_scene:
            scene_camera = target.metadata.get("crystal_scene_camera") if switching else self.view.camera_state()
        if isinstance(scene_view, dict) and not current_is_scene:
            self._view_before_crystal_scene = self._view_settings_for_crystal_scene()
        elif current_is_scene and not restore_scene:
            previous = getattr(self, "_view_before_crystal_scene", None)
            if isinstance(previous, dict):
                self._apply_captured_crystal_scene_view(previous)
        return restore_scene, scene_view, scene_camera

    def _show_crystal_scene_issues(self, mol) -> None:
        messages = [str(issue.get("message", "")) for issue in mol.metadata.get("crystal_scene_issues") or () if isinstance(issue, dict)]
        if any(messages):
            self.statusBar().showMessage(" / ".join(filter(None, messages)), 10000)

    def _save_current_crystal_scene(self, mol) -> bool:
        path = mol.metadata.get("crystal_scene_path")
        if not path:
            return False
        try:
            self.save_crystal_scene_to_path(path)
        except (OSError, ValueError) as exc:
            from molecule_editor.gui.message_boxes import safe_warning

            safe_warning(self, "結晶シーン保存エラー", str(exc))
            return True
        mol.modified = False
        self._update_tree_for_molecule(mol)
        return True

    def capture_current_crystal_scene(self, *, export=None) -> bytes:
        from molecule_editor.crystal.scene_storage import capture_crystal_scene

        mol = self.view.molecule
        if not self._can_save_crystal_scene(mol):
            raise ValueError("結晶シーンとして保存する構造を選択してください。")
        snapshot_mol = copy(mol)
        snapshot_mol.metadata = dict(mol.metadata)
        snapshot_mol.metadata["crystal_scene_view"] = self._view_settings_for_crystal_scene()
        snapshot_mol.metadata["camera_projection_mode"] = self.view.camera_projection_mode
        if export is None:
            export = snapshot_mol.metadata.get("crystal_scene_export")
        return capture_crystal_scene(snapshot_mol, camera=self.view.camera_state(), export=export)

    def save_crystal_scene_to_path(self, path: str | Path) -> Path:
        from molecule_editor.crystal.scene_storage import write_crystal_scene

        target = Path(path)
        if target.suffix.lower() != CRYSTAL_SCENE_SUFFIX:
            target = target.with_name(target.name + CRYSTAL_SCENE_SUFFIX)
        write_crystal_scene(target, self.capture_current_crystal_scene())
        self.statusBar().showMessage(f"結晶シーンを保存しました。{target}", 5000)
        return target

    def save_crystal_scene_as(self) -> None:
        mol = self.view.molecule
        if not self._can_save_crystal_scene(mol):
            return
        path, _ = get_save_file_name(
            self, title="結晶シーンを保存", suggested_name=f"{Path(mol.name).stem}{CRYSTAL_SCENE_SUFFIX}",
            file_filter=CRYSTAL_SCENE_FILTER,
        )
        if path:
            try:
                target = self.save_crystal_scene_to_path(path)
                if mol.metadata.get("editable_copy_of_document_kind") == "crystal" and not mol.path:
                    mol.path = str(target)
                    mol.metadata["crystal_scene_path"] = str(target)
                    mol.modified = False
                    self._update_tree_for_molecule(mol)
                    self._update_actions_enabled()
            except (OSError, ValueError) as exc:
                from molecule_editor.gui.message_boxes import safe_warning

                safe_warning(self, "結晶シーン保存エラー", str(exc))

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
                directory = self._choose_export_directory(dialog, "保存フォルダを選択", dir_edit.text())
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
                write_publication_crystal_svg,
            )

            if settings is None:
                settings = mol.metadata.get("crystal_scene_export") or {"width_mm": 88, "dpi": 600, "margin_mm": 3}
            opts = settings if isinstance(settings, CrystalFigureExportSettings) else CrystalFigureExportSettings.from_dict(settings)
            target = Path(path)
            if target.suffix.lower() == ".svg":
                plan = build_publication_crystal_figure_plan(mol, target, opts)
                write_publication_crystal_svg(target, plan)
                self.statusBar().showMessage(f"結晶図SVGを書き出しました: {target}", 5000)
                return plan
            if not target.suffix:
                target = target.with_suffix(".png")
            if target.suffix.lower() != ".png":
                raise ValueError("結晶図の出力形式はPNGまたはSVGを指定してください。")
            from molecule_editor.crystal.scene_storage import _write_scene_bytes, restore_crystal_scene_file, write_crystal_scene
            from molecule_editor.gui.crystal_figure_png import capture_crystal_figure_png

            opts = replace(opts, view_axis=None, file_format="png").clipped()
            viewport_width, viewport_height = self.view.render_window.GetSize()
            if min(viewport_width, viewport_height) < 1:
                raise RuntimeError("出力する結晶図を3Dビューに表示してください。")
            width, height = opts.pixel_dimensions(aspect=viewport_width / viewport_height)
            width_mm, height_mm = opts.width_mm, opts.height_mm
            if width_mm is not None or height_mm is not None:
                width_mm = width_mm if width_mm is not None else width * 25.4 / opts.dpi
                height_mm = height_mm if height_mm is not None else height * 25.4 / opts.dpi
            opts = replace(opts, width=width, height=height, width_mm=width_mm, height_mm=height_mm)
            self.view.settle_crystal_figure_rendering()
            snapshot = self.capture_current_crystal_scene(export=opts.as_dict()) if opts.extra.get("save_scene", True) else None
            image = capture_crystal_figure_png(self.view, opts)
            output = QtCore.QSaveFile(str(target))
            if not output.open(QtCore.QIODevice.OpenModeFlag.WriteOnly):
                raise OSError(output.errorString())
            if not image.save(output, "PNG"):
                output.cancelWriting()
                raise OSError(f"結晶図PNGを書き出せませんでした。{target}")
            files = []
            caption = "\n".join(text for text in (image.text("Molevia Hirshfeld caption"),
                                                    image.text("Molevia crystal analyses caption")) if text)
            if caption:
                files.append((target.with_suffix(".txt"), caption.encode("utf-8"), _write_scene_bytes))
            if snapshot is not None:
                files.append((target.with_suffix(CRYSTAL_SCENE_SUFFIX), snapshot, write_crystal_scene))
            updated = []
            try:
                for sidecar, data, write in files:
                    previous = sidecar.read_bytes() if sidecar.exists() else None
                    write(sidecar, data)
                    updated.append((sidecar, previous))
                if not output.commit():
                    raise OSError(output.errorString())
            except OSError:
                for sidecar, previous in reversed(updated):
                    restore_crystal_scene_file(sidecar, previous)
                raise
            plan = build_publication_crystal_figure_plan(mol, target, replace(opts, width=image.width(), height=image.height()))
            description = "結晶図PNGとシーン" if snapshot is not None else "結晶図PNG"
            notes = _crystal_figure_image_notes(image).replace("\n", " ")
            self.statusBar().showMessage(f"{description}を書き出しました。{target} {notes}".rstrip(), 8000 if notes else 5000)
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

            if suffix == ".png":
                settings = self._crystal_figure_png_settings_dialog(mol.metadata.get("crystal_scene_export"))
                if settings is not None:
                    try:
                        self.export_publication_crystal_figure_to_path(path, settings)
                    except (OSError, ValueError, RuntimeError) as exc:
                        safe_warning(self, "結晶図書き出しエラー", str(exc))
                return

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

    def _crystal_figure_png_settings_dialog(self, saved, *, preview_capture=None, parent=None):
        from molecule_editor.crystal.publication_export import CrystalFigureExportSettings
        from molecule_editor.gui.crystal_figure_png import capture_crystal_figure_png
        from molecule_editor.gui.message_boxes import safe_warning

        defaults = CrystalFigureExportSettings.from_dict(saved) if isinstance(saved, dict) else CrystalFigureExportSettings(
            width_mm=88, dpi=600, margin_mm=3, view_axis=None,
        )
        dialog = QtWidgets.QDialog(parent or self)
        apply_app_icon(dialog)
        dialog.setWindowTitle("結晶図PNGの出力設定")
        form = QtWidgets.QFormLayout(dialog)
        dimensions = {}
        for key, label, value, low, high, unit in (
            ("width_mm", "幅", defaults.width_mm or 88, 1, 450, " mm"),
            ("height_mm", "高さ", defaults.height_mm or 0, 0, 450, " mm"),
            ("margin_mm", "余白", defaults.margin_mm, 0, 50, " mm"),
            ("font_size_pt", "原子ラベルの文字サイズ", defaults.font_size_pt, 1, 72, " pt"),
            ("line_width_pt", "線の太さ", defaults.line_width_pt, 0.1, 10, " pt"),
        ):
            field = QtWidgets.QDoubleSpinBox(dialog)
            field.setRange(low, high)
            field.setSuffix(unit)
            field.setValue(value)
            if key == "height_mm":
                field.setSpecialValueText("表示の縦横比に合わせる")
            form.addRow(label, field)
            dimensions[key] = field
        dpi = QtWidgets.QSpinBox(dialog)
        dpi.setRange(72, 1200)
        dpi.setSuffix(" dpi")
        dpi.setValue(defaults.dpi)
        form.addRow("解像度", dpi)
        transparent = QtWidgets.QCheckBox("背景を透明にする", dialog)
        transparent.setChecked(defaults.transparent_background)
        form.addRow(transparent)
        save_scene = QtWidgets.QCheckBox("同じ状態の結晶シーンを同時に保存する", dialog)
        save_scene.setChecked(bool(defaults.extra.get("save_scene", True)))
        if preview_capture is None:
            form.addRow(save_scene)
        else:
            save_scene.hide()

        def current_settings():
            values = {key: field.value() for key, field in dimensions.items()}
            values["height_mm"] = values["height_mm"] or None
            return replace(defaults, **values, dpi=dpi.value(), transparent_background=transparent.isChecked(),
                           view_axis=None, extra={**defaults.extra, "save_scene": save_scene.isChecked()})

        def preview_image():
            try:
                if preview_capture is not None:
                    image = preview_capture(current_settings())
                else:
                    self.view.settle_crystal_figure_rendering()
                    image = capture_crystal_figure_png(self.view, current_settings())
            except (ValueError, RuntimeError) as exc:
                safe_warning(dialog, "結晶図PNGのプレビュー", str(exc))
                return
            preview = QtWidgets.QDialog(dialog)
            preview.setWindowTitle("結晶図PNGのプレビュー")
            layout = QtWidgets.QVBoxLayout(preview)
            pixmap = QtGui.QPixmap.fromImage(image).scaled(
                720, 540, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation,
            )
            label = QtWidgets.QLabel(preview)
            label.setObjectName("crystal_figure_png_preview_image")
            label.setPixmap(pixmap)
            layout.addWidget(label, alignment=QtCore.Qt.AlignCenter)
            size = f"{image.width()} × {image.height()} px / {dpi.value()} dpi"
            layout.addWidget(QtWidgets.QLabel("\n".join(filter(None, (size, _crystal_figure_image_notes(image)))), preview))
            close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close, parent=preview)
            close.rejected.connect(preview.reject)
            layout.addWidget(close)
            preview.exec()

        preview_button = QtWidgets.QPushButton("プレビュー", dialog)
        preview_button.setObjectName("crystal_figure_png_preview_button")
        preview_button.clicked.connect(preview_image)
        form.addRow(preview_button)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return None
        return current_settings()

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
