"""Interactive comparison of crystal figure panels using the existing molecule view."""

from __future__ import annotations

from copy import copy
from dataclasses import replace
from pathlib import Path

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.crystal.analysis_layers import shared_energy_scales
from molecule_editor.crystal.comparison_figure import (
    COMPARISON_FILTER, ComparisonPanel, CrystalComparison, comparison_caption,
    comparison_parallel_scale, read_crystal_comparison, write_crystal_comparison,
)
from molecule_editor.crystal.external_field_display import shared_field_legends, shared_field_ranges
from molecule_editor.crystal.scene_storage import capture_crystal_scene
from molecule_editor.gui.file_dialogs import get_open_file_name, get_save_file_name
from molecule_editor.gui.message_boxes import safe_warning
from molecule_editor.gui.molecule_view import VTKMoleculeView


def _index_pairs(text: str) -> list[list[int]]:
    try:
        pairs = [[int(number) - 1 for number in pair.split(":")] for pair in text.replace(",", " ").split()]
    except ValueError as exc:
        raise ValueError("原子の対応を 1:2 3:4 の形式で入力してください。") from exc
    if any(len(pair) != 2 or min(pair) < 0 for pair in pairs):
        raise ValueError("原子の対応を 1:2 3:4 の形式で入力してください。")
    return pairs


class CrystalComparisonDialog(QtWidgets.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("結晶構造の比較と図版")
        self.resize(1180, 760)
        self.path = Path.cwd() / "comparison.molevia-comparison"
        self._views = []
        self._captions = []
        self._frames = []
        self._fit = None
        self._caption_override = None
        self._overlay = None
        self._overlay_key = None
        self._independent_cameras = {}
        self._updating_camera = False
        self._pending_camera = None
        self._stored_field_ranges = None
        self._stored_energy_scales = None
        self._field_ranges = {}
        self._energy_scales = {}
        self._export = CrystalComparison(()).export
        layout = QtWidgets.QVBoxLayout(self)
        buttons = QtWidgets.QHBoxLayout()
        for text, handler in (
            ("現在の結晶を追加", self.add_current), ("パネルへ現在の結晶を反映", self.replace_current),
            ("選択パネルを削除", self.remove_selected), ("比較を開く…", self.open_dialog),
            ("保存…", self.save_dialog), ("全パネルのPNGを書き出す…", self.export_dialog),
        ):
            button = QtWidgets.QPushButton(text, self)
            button.clicked.connect(handler)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        controls = QtWidgets.QHBoxLayout()
        self.selected = QtWidgets.QComboBox(self)
        self.selected.currentIndexChanged.connect(self._active_changed)
        self.mode = QtWidgets.QComboBox(self)
        for text, code in (("横並び", "panels"), ("重ね合わせ", "overlay"), ("表示切替", "alternate")):
            self.mode.addItem(text, code)
        self.mode.currentIndexChanged.connect(self._arrange)
        self.common = QtWidgets.QCheckBox("共通倍率", self)
        self.common.toggled.connect(self._change_scale_mode)
        self.scale = QtWidgets.QDoubleSpinBox(self)
        self.scale.setRange(0.001, 100)
        self.scale.setDecimals(3)
        self.scale.setSingleStep(0.05)
        self.scale.setValue(0.5)
        self.scale.setSuffix(" Å/mm")
        self.scale.valueChanged.connect(self._update_scales)
        self.sync = QtWidgets.QCheckBox("カメラを同期", self)
        self.sync.toggled.connect(lambda enabled: self._queue_camera(self.selected.currentIndex()) if enabled else None)
        self.common_fields = QtWidgets.QCheckBox("外部場・エネルギーの共通尺度", self)
        self.common_fields.toggled.connect(self._change_field_ranges)
        for widget in (self.selected, self.mode, self.common, self.scale, self.sync, self.common_fields):
            controls.addWidget(widget)
        for text, handler in (("前へ移動", self.move_selected_forward), ("パネル表示…", self.panel_dialog),
                              ("剛体fit…", self.fit_dialog), ("図説明…", self.caption_dialog)):
            button = QtWidgets.QPushButton(text, self)
            controls.addWidget(button)
            button.clicked.connect(handler)
        layout.addLayout(controls)
        self.stack = QtWidgets.QStackedWidget(self)
        self.grid_page = QtWidgets.QWidget(self.stack)
        self.grid = QtWidgets.QGridLayout(self.grid_page)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(self.grid_page)
        layout.addWidget(self.stack, 1)
        self._field_legend = QtWidgets.QLabel(self)
        self._field_legend.hide()
        layout.addWidget(self._field_legend)
        self.status = QtWidgets.QLabel("比較する結晶を2〜4枚追加してください。", self)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

    def _report(self, action):
        try:
            return action()
        except (ValueError, OSError, RuntimeError) as exc:
            safe_warning(self, "結晶比較", str(exc))
            return None

    def _apply_view_options(self, view, molecule):
        state = molecule.metadata.get("crystal_scene_view") or {}
        for key, value in (state.get("visual") or {}).items():
            if key in {"display_mode", "color_mode", "style_mode", "bond_order_display_mode", "atom_label_mode", "outline_emphasis_enabled"}:
                setattr(view, key, value)
        for key, value in (state.get("overlays") or {}).items():
            if key in {"cell_visible", "hbond_visible", "short_contact_visible", "halogen_visible", "pi_visible", "ch_pi_visible", "ellipsoid_visible", "custom_contact_visible"}:
                setattr(view, f"crystal_{key}", bool(value))
        view.crystal_ellipsoid_probability = state.get("ellipsoid_probability", 50)
        view.crystal_ellipsoid_style = state.get("ellipsoid_style", "solid")
        view.crystal_custom_contacts = list(state.get("custom_contacts") or ())
        view.renderer.SetBackground(*(state.get("background_rgb") or (1, 1, 1)))
        view.set_axes_visible(bool(state.get("axes_visible", False)))

    def add_panel(self, panel: ComparisonPanel) -> int:
        if len(self._views) >= 4:
            raise ValueError("追加できるパネルは4枚までです。")
        molecule = panel.molecule(self.path)
        if not molecule.atoms:
            raise ValueError("表示できる原子を含むパネルが必要です。")
        frame = QtWidgets.QWidget(self.grid_page)
        layout = QtWidgets.QVBoxLayout(frame)
        layout.setContentsMargins(0, 0, 0, 0)
        title = QtWidgets.QLineEdit(panel.title, frame)
        title.setAccessibleName("パネルの題名")
        layout.addWidget(title)
        view = VTKMoleculeView(frame)
        view.setMinimumSize(160, 130)
        layout.addWidget(view, 1)
        self._apply_view_options(view, molecule)
        view.camera_projection_mode = molecule.metadata.get("camera_projection_mode") or "Orthographic"
        camera = molecule.metadata.get("crystal_scene_camera")
        view.set_molecule(molecule, reset_camera=camera is None, camera_state=camera)
        view.vtk_widget.installEventFilter(self)
        view.renderer.GetActiveCamera().AddObserver("ModifiedEvent", lambda *_: self._camera_from_view(view))
        index = len(self._views)
        self._views.append(view)
        if self.common.isChecked():
            self._independent_cameras[view] = panel.independent_camera or view.camera_state()
        self._frames.append(frame)
        self._captions.append(title)
        self.selected.addItem(panel.title)
        title.textChanged.connect(lambda text: self._rename_panel(title, text))
        self._stored_field_ranges = None
        self._stored_energy_scales = None
        self._arrange()
        issues = molecule.metadata.get("crystal_scene_issues") or ()
        if issues:
            self.status.setText(" / ".join(str(issue.get("message")) for issue in issues))
        return index

    def _rename_panel(self, title, text):
        self.selected.setItemText(self._captions.index(title), text)
        self._update_field_ranges()

    def _source_panel(self):
        source = self.parent()
        return ComparisonPanel(source.view.molecule.name if source.view.molecule else "結晶", source.capture_current_crystal_scene())

    def add_current(self):
        self._report(lambda: self.add_panel(self._source_panel()))

    def replace_current(self):
        def replace_panel():
            index = self.selected.currentIndex()
            if index == -1:
                return self.add_panel(self._source_panel())
            panel = self._source_panel()
            molecule = panel.molecule(self.path)
            self._fit = None
            self._stored_field_ranges = None
            self._stored_energy_scales = None
            view = self._views[index]
            self._apply_view_options(view, molecule)
            view.set_molecule(molecule, reset_camera=False, camera_state=molecule.metadata.get("crystal_scene_camera"))
            if self.common.isChecked():
                self._independent_cameras[view] = view.camera_state()
            self._captions[index].setText(panel.title)
            self._arrange()
        self._report(replace_panel)

    def remove_selected(self):
        index = self.selected.currentIndex()
        if index < 0:
            return
        self._fit = None
        self._stored_field_ranges = None
        self._stored_energy_scales = None
        view = self._views.pop(index)
        self._independent_cameras.pop(view, None)
        view.shutdown_vtk()
        self._captions.pop(index)
        self._frames.pop(index).deleteLater()
        self.selected.removeItem(index)
        self._arrange()

    def move_selected_forward(self):
        index = self.selected.currentIndex()
        if index < 1:
            return
        for items in (self._views, self._frames, self._captions):
            items[index - 1], items[index] = items[index], items[index - 1]
        with QtCore.QSignalBlocker(self.selected):
            self.selected.setItemText(index - 1, self._captions[index - 1].text())
            self.selected.setItemText(index, self._captions[index].text())
            self.selected.setCurrentIndex(index - 1)
        if self._fit:
            self._fit = dict(self._fit, panels=[index if i == index - 1 else index - 1 if i == index else i for i in self._fit["panels"]])
        self._arrange()

    def panel_dialog(self):
        index = self.selected.currentIndex()
        if index < 0:
            return
        view = self._views[index]
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("比較パネルの表示")
        form = QtWidgets.QFormLayout(dialog)
        style = QtWidgets.QComboBox(dialog)
        for text, value in (("現在の設定", None), ("球棒", "Ball-and-stick"), ("細線", "Line"),
                            ("空間充填", "VDW"), ("原子変位楕円体", "Ellipsoid")):
            style.addItem(text, value)
        form.addRow("全体の表示形式", style)
        cell = QtWidgets.QCheckBox("単位胞を表示", dialog)
        cell.setChecked(view.crystal_cell_visible)
        form.addRow(cell)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        if style.currentData() is not None:
            state = view.molecule.metadata.setdefault("crystal_figure_state", {})
            state["base_style"] = style.currentData()
        view.set_crystal_cell_visible(cell.isChecked())
        view.refresh_scene(reset_camera=False)
        self._overlay_key = None
        if self.mode.currentData() == "overlay" and self._fit:
            self._arrange()

    def _camera_from_view(self, view):
        if self.sync.isChecked() and view in self._views and not self._updating_camera:
            self._queue_camera(self._views.index(view))

    def _queue_camera(self, index):
        if index >= 0 and index < len(self._views):
            if self._pending_camera is None:
                QtCore.QTimer.singleShot(0, self._sync_orientation)
            self._pending_camera = self._views[index]

    def _sync_orientation(self):
        source, self._pending_camera = self._pending_camera, None
        if not self.sync.isChecked() or source not in self._views:
            return
        source_camera = source.renderer.GetActiveCamera()
        direction = np.asarray(source_camera.GetDirectionOfProjection())
        self._updating_camera = True
        try:
            for view in self._views:
                if view is source:
                    continue
                camera = view.renderer.GetActiveCamera()
                camera.SetPosition(*(np.asarray(camera.GetFocalPoint()) - direction * camera.GetDistance()))
                camera.SetViewUp(*source_camera.GetViewUp())
                if not self.common.isChecked():
                    camera.SetParallelScale(source_camera.GetParallelScale())
                view.renderer.ResetCameraClippingRange()
                view._render()
        finally:
            self._updating_camera = False

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.Type.Resize:
            QtCore.QTimer.singleShot(0, self._update_scales)
        return super().eventFilter(watched, event)

    def _update_scales(self):
        if not self.common.isChecked():
            return
        self._updating_camera = True
        try:
            for view in self._views:
                camera = view.renderer.GetActiveCamera()
                camera.ParallelProjectionOn()
                height = view.vtk_widget.height()
                if height > 0:
                    camera.SetParallelScale(comparison_parallel_scale(height, round(self.logicalDpiY()), self.scale.value()))
                view._render()
        finally:
            self._updating_camera = False

    def _change_scale_mode(self, enabled):
        if enabled:
            self._independent_cameras = {view: view.camera_state() for view in self._views}
            self._update_scales()
            return
        self._updating_camera = True
        try:
            for view, state in self._independent_cameras.items():
                view.restore_camera_state(state)
        finally:
            self._updating_camera = False
        self._independent_cameras.clear()

    def _active_changed(self):
        if self.mode.currentData() != "panels":
            self._arrange()

    def _arrange(self):
        self._update_field_ranges()
        alternate = self.mode.currentData() == "alternate"
        if self.mode.currentData() == "overlay" and self._fit:
            self._show_overlay()
            return
        self.stack.setCurrentWidget(self.grid_page)
        for index, frame in enumerate(self._frames):
            row, column = divmod(index, 2)
            self.grid.addWidget(frame, 0 if alternate else row, 0 if alternate else column)
            frame.setVisible(not alternate or index == self.selected.currentIndex())
        self._update_scales()

    def _change_field_ranges(self):
        self._stored_field_ranges = None
        self._stored_energy_scales = None
        self._arrange()

    def _update_field_ranges(self):
        molecules = [view.molecule for view in self._views]
        ranges = shared_field_ranges(molecules) if self.common_fields.isChecked() else {}
        if self._stored_field_ranges:
            ranges = {key: self._stored_field_ranges.get(key, bounds) for key, bounds in ranges.items()}
        self._field_ranges = ranges
        scales = shared_energy_scales(molecules) if self.common_fields.isChecked() else {}
        if self._stored_energy_scales:
            scales = {key: self._stored_energy_scales.get(key, value) for key, value in scales.items()}
        self._energy_scales = scales
        for view in self._views:
            if scales == getattr(view, "_crystal_energy_scale_overrides", {}):
                continue
            from molecule_editor.gui.crystal_analysis_view import refresh_analysis_view

            view._crystal_energy_scale_overrides = scales
            refresh_analysis_view(view)
            view._render()
            self._overlay_key = None
        for view in self._views:
            if ranges == getattr(view, "_crystal_external_field_scale_overrides", {}):
                continue
            from molecule_editor.gui.crystal_external_field_view import refresh_external_field_view

            view._crystal_external_field_global_legend = True
            view._crystal_external_field_scale_overrides = ranges
            refresh_external_field_view(view)
            view._render()
            self._overlay_key = None
        legends = shared_field_legends(molecules, (title.text() for title in self._captions), ranges)
        self._field_legend.setVisible(bool(legends))
        if legends:
            from molecule_editor.gui.crystal_external_field_view import draw_field_legend

            line = self._field_legend.fontMetrics().height() + 1
            width = 500
            pixmap = QtGui.QPixmap(width, 3 * line * len(legends))
            pixmap.fill(QtCore.Qt.white)
            painter = QtGui.QPainter(pixmap)
            try:
                painter.setFont(self._field_legend.font())
                for index, legend in enumerate(legends):
                    draw_field_legend(painter, legend, 4, 3 * line * index, width - 8, line)
            finally:
                painter.end()
            self._field_legend.setPixmap(pixmap)
            self._field_legend.setToolTip("\n".join(legend.title for legend in legends))
        elif scales:
            self._field_legend.setText("共通円柱尺度 " + " / ".join(f"{key} · {scale:g} Å/(kJ/mol)" for key, scale in scales.items()))
            self._field_legend.show()
        elif self.common_fields.isChecked() and not ranges:
            self._field_legend.setText("同じ物理量と単位の外部場またはエネルギーを2枚以上のパネルに追加してください。")
            self._field_legend.show()

    def _show_overlay(self):
        from molecule_editor.gui.crystal_comparison_overlay import build_comparison_overlay

        if self._overlay is None:
            self._overlay = VTKMoleculeView(self.stack)
            self.stack.addWidget(self._overlay)
        a, b = self._fit["panels"]
        key = (self._views[a], self._views[b], id(self._fit["result"]))
        self.stack.setCurrentWidget(self._overlay)
        if self._overlay_key == key:
            return
        saved = self._fit.get("overlay_camera")
        build_comparison_overlay(self._overlay, self._views[a], self._views[b], self._fit["result"], saved_camera=saved)
        self._overlay_key = key

    def snapshot(self) -> CrystalComparison:
        panels = []
        for title, view in zip(self._captions, self._views, strict=True):
            view.settle_crystal_figure_rendering()
            molecule = copy(view.molecule)
            molecule.metadata = dict(molecule.metadata)
            state = dict(molecule.metadata.get("crystal_scene_view") or {})
            state["overlays"] = {**(state.get("overlays") or {}), "cell_visible": bool(view.crystal_cell_visible)}
            molecule.metadata["crystal_scene_view"] = state
            panels.append(ComparisonPanel(title.text(), capture_crystal_scene(molecule, camera=view.camera_state()), self._independent_cameras.get(view)))
        fit = dict(self._fit, overlay_camera=self._overlay.camera_state()) if self._fit and self._overlay is not None else self._fit
        export = replace(self._export, extra={**self._export.extra, "comparison_layout": "all_panels"})
        return CrystalComparison(tuple(panels), self.scale.value() if self.common.isChecked() else None,
                                 self.sync.isChecked(), str(self.mode.currentData()), max(0, self.selected.currentIndex()),
                                 fit, self._caption_override, export, dict(self._field_ranges), dict(self._energy_scales))

    def load(self, path):
        from molecule_editor.crystal.structure_comparison import validate_comparison_fit

        path = Path(path)
        comparison = read_crystal_comparison(path)
        restored = [panel.molecule(path) for panel in comparison.panels]
        fit = comparison.fit
        fit_issue = ""
        if fit is not None:
            try:
                a, b = fit["panels"]
                if not 0 <= a < len(restored) or not 0 <= b < len(restored) or a == b:
                    raise ValueError("原子対応のパネルが解決できません。")
                validate_comparison_fit(fit["result"], reference=restored[a], mobile=restored[b])
            except (ValueError, KeyError, TypeError) as exc:
                fit = None
                fit_issue = str(exc)
        while self._views:
            self.remove_selected()
        self.path = path
        self._export = comparison.export
        self._caption_override = comparison.caption_override
        self.common.setChecked(False)
        self.common_fields.setChecked(False)
        self.sync.setChecked(False)
        for panel in comparison.panels:
            self.add_panel(panel)
        self._fit = fit
        self.selected.setCurrentIndex(comparison.active_panel)
        self.mode.setCurrentIndex(self.mode.findData(comparison.view_mode if fit or comparison.view_mode != "overlay" else "panels"))
        if comparison.angstrom_per_mm is not None:
            self.scale.setValue(comparison.angstrom_per_mm)
        self.common.setChecked(comparison.angstrom_per_mm is not None)
        with QtCore.QSignalBlocker(self.common_fields):
            self.common_fields.setChecked(bool(comparison.field_ranges or comparison.energy_scales))
        self._stored_field_ranges = comparison.field_ranges
        self._stored_energy_scales = comparison.energy_scales
        if self.common.isChecked():
            for view, panel in zip(self._views, comparison.panels, strict=True):
                if panel.independent_camera is not None:
                    self._independent_cameras[view] = panel.independent_camera
        with QtCore.QSignalBlocker(self.sync):
            self.sync.setChecked(comparison.sync_cameras)
        self._arrange()
        if fit_issue:
            self.status.setText(fit_issue)

    def open_dialog(self):
        path, _ = get_open_file_name(self, title="結晶比較を開く", file_filter=COMPARISON_FILTER)
        if path:
            self._report(lambda: self.load(path))

    def save(self, path):
        self.path = write_crystal_comparison(path, self.snapshot())
        self.status.setText(f"比較シーンを保存しました。{self.path}")
        return self.path

    def save_dialog(self):
        path, _ = get_save_file_name(self, title="結晶比較を保存", suggested_name=self.path.name, file_filter=COMPARISON_FILTER)
        if path:
            self._report(lambda: self.save(path))

    def export_png(self, path):
        from molecule_editor.gui.crystal_comparison_png import export_comparison_image

        target = export_comparison_image(path, self.snapshot(), self._views)
        self.status.setText(f"PNG・図説明・比較シーンを書き出しました。{target}")
        return target

    def export_dialog(self):
        from molecule_editor.gui.crystal_comparison_png import render_comparison_image

        path, _ = get_save_file_name(self, title="比較の全パネルをPNGへ出力", suggested_name=self.path.with_suffix(".png").name, file_filter="PNG (*.png)")
        if path:
            settings = self.parent()._crystal_figure_png_settings_dialog(
                self._export.as_dict(), parent=self,
                preview_capture=lambda options: render_comparison_image(replace(self.snapshot(), export=options), self._views),
            )
            if settings is not None:
                self._export = replace(settings, view_axis=None)
                self._report(lambda: self.export_png(path))

    def caption_dialog(self):
        def edit():
            draft = comparison_caption(replace(self.snapshot(), caption_override=None), self.path)
            current = draft if self._caption_override is None else self._caption_override
            answer, ok = QtWidgets.QInputDialog.getMultiLineText(self, "比較図の説明", "生成した下書き。編集した内容はシーンに保存します。", current)
            if ok:
                self._caption_override = None if answer == draft else answer
        self._report(edit)

    def fit_panels(self, reference, mobile, pairs, *, evaluation_pairs=None, fit_weights=None, evaluation_weights=None, mapping_method="manual"):
        from molecule_editor.crystal.structure_comparison import fit_crystal_structures

        if reference == mobile or not 0 <= reference < len(self._views) or not 0 <= mobile < len(self._views):
            raise ValueError("比較する2つのパネルを指定してください。")
        result = fit_crystal_structures(self._views[reference].molecule, self._views[mobile].molecule, pairs,
                                        evaluation_pairs=evaluation_pairs, fit_weights=fit_weights,
                                        evaluation_weights=evaluation_weights, mapping_method=mapping_method)
        self._fit = {"panels": [reference, mobile], "result": result}
        self.status.setText(f"fit RMSD {result['fit_rmsd']:.4g} Å、評価RMSD {result['evaluation_rmsd']:.4g} Å")
        self.mode.setCurrentIndex(self.mode.findData("overlay"))
        self._arrange()
        return result

    def fit_dialog(self):
        from molecule_editor.crystal.structure_comparison import discover_atom_mapping

        if len(self._views) < 2:
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("剛体fitの原子対応")
        form = QtWidgets.QFormLayout(dialog)
        reference, mobile = QtWidgets.QComboBox(dialog), QtWidgets.QComboBox(dialog)
        for control in (reference, mobile):
            control.addItems([title.text() for title in self._captions])
        mobile.setCurrentIndex(1)
        previous = self._fit
        if previous:
            reference.setCurrentIndex(previous["panels"][0])
            mobile.setCurrentIndex(previous["panels"][1])
        form.addRow("基準パネル", reference)
        form.addRow("移動パネル", mobile)
        proposal = QtWidgets.QComboBox(dialog)
        proposal.addItems(["全重原子", "両パネルで選択した原子・環"])
        form.addRow("候補を探す集合", proposal)
        mapping, evaluation = QtWidgets.QLineEdit(dialog), QtWidgets.QLineEdit(dialog)
        fit_weights, evaluation_weights = QtWidgets.QLineEdit(dialog), QtWidgets.QLineEdit(dialog)
        candidates = QtWidgets.QLabel(dialog)
        candidates.setWordWrap(True)
        choice_list = QtWidgets.QListWidget(dialog)
        choice_list.setMaximumHeight(100)
        choice_list.itemClicked.connect(lambda item: mapping.setText(item.text()))
        methods = {}
        if previous:
            result = previous["result"]
            for control, key in ((mapping, "fit_pairs"), (evaluation, "evaluation_pairs")):
                control.setText(" ".join(f"{item['reference_index'] + 1}:{item['mobile_index'] + 1}" for item in result[key]))
            for control, key in ((fit_weights, "fit_weights"), (evaluation_weights, "evaluation_weights")):
                control.setText(" ".join(f"{weight:.12g}" for weight in result[key]))
            candidates.setText(f"fit RMSD {result['fit_rmsd']:.4g} Å、評価RMSD {result['evaluation_rmsd']:.4g} Å")
        suggest = QtWidgets.QPushButton("原子対応の候補を探す", dialog)
        form.addRow(suggest)
        form.addRow(candidates)
        form.addRow("選べる対応", choice_list)
        form.addRow("fitの対応（1:2 3:4）", mapping)
        form.addRow("評価の対応（空欄でfitと同じ）", evaluation)
        form.addRow("fitの重み（空欄で等重み）", fit_weights)
        form.addRow("評価の重み（空欄で等重み）", evaluation_weights)

        def suggest_pairs():
            left, right = self._views[reference.currentIndex()], self._views[mobile.currentIndex()]
            try:
                choice_list.clear()
                result = discover_atom_mapping(left.molecule, right.molecule,
                    reference_indices=left.selected_atoms if proposal.currentIndex() else None,
                    mobile_indices=right.selected_atoms if proposal.currentIndex() else None)
                mapping.setText(" ".join(f"{i + 1}:{j + 1}" for i, j in result["pairs"]))
                choices = [" ".join(f"{i + 1}:{j + 1}" for i, j in option) for option in result["candidates"]]
                choice_list.addItems(choices)
                candidates.setText("\n".join((str(result["status"]), *result["unresolved"])))
                methods.update({(reference.currentIndex(), mobile.currentIndex(), choice): result["method"] for choice in choices})
            except ValueError as exc:
                candidates.setText(str(exc))

        suggest.clicked.connect(suggest_pairs)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            self._report(lambda: self.fit_panels(reference.currentIndex(), mobile.currentIndex(), _index_pairs(mapping.text()),
                evaluation_pairs=_index_pairs(evaluation.text()) or None,
                fit_weights=[float(word) for word in fit_weights.text().split()] or None,
                evaluation_weights=[float(word) for word in evaluation_weights.text().split()] or None,
                mapping_method=methods.get((reference.currentIndex(), mobile.currentIndex(), mapping.text()), "manual")))

    def closeEvent(self, event):
        for view in self._views:
            view.shutdown_vtk()
        if self._overlay is not None:
            self._overlay.shutdown_vtk()
        return super().closeEvent(event)
