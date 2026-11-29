"""Component role controls and crystal figure recipe actions."""

from __future__ import annotations

from copy import copy
from dataclasses import replace
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from molecule_editor.gui.file_dialogs import get_open_file_name, get_open_file_names, get_save_file_name
from molecule_editor.gui.message_boxes import safe_warning


_RECIPE_FILTER = "結晶図レシピ (*.molevia-recipe)"


def _recipe_report(application) -> str:
    lines = list(application.notes)
    for reference in application.references:
        if reference.status not in {"resolved", "manual"}:
            lines.append(f"{reference.status} — {reference.source_id} ({len(reference.candidates)} candidates)")
    return "\n".join(lines) or "レシピの参照を解決しました。"


def _apply_recipe_view(view, settings: dict) -> None:
    visual = settings.get("visual") or {}
    setters = {
        "display_mode": "set_display_mode", "color_mode": "set_color_mode", "style_mode": "set_style_mode",
        "bond_order_display_mode": "set_bond_order_display_mode", "atom_label_mode": "set_atom_label_mode",
        "outline_emphasis_enabled": "set_outline_emphasis_enabled",
    }
    for key, setter in setters.items():
        if key in visual:
            getattr(view, setter)(visual[key])
    for key, value in (settings.get("overlays") or {}).items():
        name = f"crystal_{key}"
        if isinstance(value, bool) and hasattr(view, name):
            setattr(view, name, value)
    if "ellipsoid_probability" in settings:
        view.crystal_ellipsoid_probability = max(10, min(99, int(settings["ellipsoid_probability"])))
    if "ellipsoid_style" in settings:
        view.crystal_ellipsoid_style = settings["ellipsoid_style"]
    view.crystal_custom_contacts = list(settings.get("custom_contacts") or ())
    if "axes_visible" in settings:
        view.set_axes_visible(bool(settings["axes_visible"]))
    background = settings.get("background_rgb")
    if isinstance(background, (list, tuple)) and len(background) == 3:
        view.renderer.SetBackground(*background)


class CrystalRecipeActionsMixin:
    def show_crystal_component_roles_dialog(self) -> None:
        from molecule_editor.crystal.component_roles import ROLE_NAMES, assign_component_role, component_role_rows

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        rows = component_role_rows(mol)
        if not rows:
            return
        state = self._crystal_figure_state()
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("結晶成分の役割と占有率")
        form = QtWidgets.QFormLayout(dialog)
        component = QtWidgets.QComboBox(dialog)
        component.setObjectName("crystal_role_component")
        for row in rows:
            bounds = "不明" if row.occupancy_min is None else f"{row.occupancy_min:g}–{row.occupancy_max:g}"
            component.addItem(f"分子 {row.component_id + 1} / {row.formula} / 占有率 {bounds}", row.component_id)
        selected = set(self.view.selected_atoms)
        match = next((i for i, row in enumerate(rows) if selected.intersection(row.indices)), 0)
        component.setCurrentIndex(match)
        form.addRow("独立分子・表示像", component)
        scope = QtWidgets.QComboBox(dialog)
        scope.setObjectName("crystal_role_scope")
        for text, key in (("同じ元siteの独立分子とその対称像", "independent_molecule"),
                          ("選択した表示分子だけ", "displayed_molecule"),
                          ("同じ元素・結合グラフの化学成分", "chemical_component")):
            scope.addItem(text, key)
        form.addRow("適用範囲", scope)
        role = QtWidgets.QComboBox(dialog)
        role.setObjectName("crystal_role_name")
        labels = {"host": "母体", "guest": "ゲスト", "solvent": "溶媒", "counterion": "対イオン", "water": "水", "other": "その他"}
        for key in ROLE_NAMES:
            role.addItem(labels[key], key)
        form.addRow("ユーザー指定の役割", role)
        name = QtWidgets.QLineEdit(dialog)
        name.setObjectName("crystal_role_label")
        form.addRow("成分名", name)
        visible = QtWidgets.QCheckBox("この成分を表示する", dialog)
        visible.setObjectName("crystal_role_visible")
        visible.setChecked(True)
        form.addRow(visible)
        style = QtWidgets.QComboBox(dialog)
        style.setObjectName("crystal_role_style")
        for text, key in (("全体設定を使う", None), ("細線", "Line"), ("球棒", "Ball-and-stick"),
                          ("空間充填", "VDW"), ("原子変位楕円体", "Ellipsoid")):
            style.addItem(text, key)
        form.addRow("描画形式", style)
        occupancy = state.get("occupancy_filter") or {}
        limits = []
        for key, text, default in (("minimum", "表示する最小占有率", 0), ("maximum", "表示する最大占有率", 1)):
            field = QtWidgets.QDoubleSpinBox(dialog)
            field.setObjectName(f"crystal_role_occupancy_{key}")
            field.setRange(0, 1)
            field.setDecimals(3)
            field.setValue(float(occupancy.get(key, default)))
            form.addRow(text, field)
            limits.append(field)
        unknown = QtWidgets.QCheckBox("占有率不明のsiteを表示する", dialog)
        unknown.setChecked(bool(occupancy.get("include_unknown", True)))
        form.addRow(unknown)
        assignments = state.get("component_roles") or []
        summary = QtWidgets.QPlainTextEdit(dialog)
        summary.setReadOnly(True)
        summary.setPlainText("\n".join(f"{item.get('label', '')} / {item.get('role')} / {item.get('scope')} / {'表示' if item.get('visible', True) else '省略'}" for item in assignments))
        summary.setMaximumHeight(110)
        form.addRow("保存済みの表示判断", summary)
        note = QtWidgets.QLabel("役割はユーザー指定として記録します。占有率は表示対象の判定に使います。", dialog)
        note.setWordWrap(True)
        form.addRow(note)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        if limits[0].value() > limits[1].value():
            safe_warning(self, "成分の表示", "最小占有率は最大占有率以下にしてください。")
            return
        try:
            updated = assign_component_role(mol, state, int(component.currentData()), role=str(role.currentData()),
                                            scope=str(scope.currentData()), label=name.text(), visible=visible.isChecked(),
                                            style=style.currentData())
        except ValueError as exc:
            safe_warning(self, "成分の表示", str(exc))
            return
        updated["occupancy_filter"] = {"minimum": limits[0].value(), "maximum": limits[1].value(),
                                       "include_unknown": unknown.isChecked(), "source": "user_defined_display_filter"}
        self._commit_crystal_figure_state(updated, "成分の役割と占有率の表示条件を保存しました。")

    def capture_current_crystal_recipe(self) -> dict:
        from molecule_editor.crystal.figure_recipe import capture_figure_recipe

        return capture_figure_recipe(self.view.molecule, camera=self.view.camera_state(),
                                     view=self._view_settings_for_crystal_scene(),
                                     export=self.view.molecule.metadata.get("crystal_scene_export") or {})

    def save_crystal_figure_recipe_dialog(self) -> None:
        from molecule_editor.crystal.figure_recipe import RECIPE_SUFFIX, write_figure_recipe

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        path, _ = get_save_file_name(self, title="結晶図レシピを保存", suggested_name=f"{Path(mol.name).stem}{RECIPE_SUFFIX}", file_filter=_RECIPE_FILTER)
        if not path:
            return
        target = Path(path)
        if target.suffix != RECIPE_SUFFIX:
            target = target.with_name(target.name + RECIPE_SUFFIX)
        try:
            write_figure_recipe(target, self.capture_current_crystal_recipe())
        except (OSError, ValueError) as exc:
            safe_warning(self, "結晶図レシピ保存", str(exc))
            return
        self.statusBar().showMessage(f"結晶図レシピを保存しました。{target}", 5000)

    def apply_crystal_figure_recipe(self, recipe: dict):
        from molecule_editor.crystal.figure_recipe import apply_figure_recipe

        mol = self.view.molecule
        application = apply_figure_recipe(mol, recipe)
        if not application.ok:
            return application
        previous = self._capture_crystal_figure_layout()
        self._apply_captured_crystal_scene_view(application.view)
        self._commit_crystal_figure_state(application.state, "結晶図レシピを適用しました。", previous_layout=previous)
        if application.camera is not None:
            self._set_camera_projection_mode("Orthographic" if application.camera.get("parallel_projection") else "Perspective")
            self.view.restore_camera_state(application.camera)
        mol.metadata["crystal_scene_export"] = application.export
        return application

    def apply_crystal_figure_recipe_dialog(self) -> None:
        from molecule_editor.crystal.figure_recipe import read_figure_recipe

        if self.view.molecule is None or not self._is_crystal_molecule(self.view.molecule):
            return
        path, _ = get_open_file_name(self, title="結晶図レシピを適用", file_filter=_RECIPE_FILTER)
        if not path:
            return
        try:
            application = self.apply_crystal_figure_recipe(read_figure_recipe(path))
        except (OSError, ValueError) as exc:
            safe_warning(self, "結晶図レシピ", str(exc))
            return
        if not application.ok or application.notes:
            QtWidgets.QMessageBox.information(self, "結晶図レシピの適用結果", _recipe_report(application))

    def batch_crystal_figure_recipe_dialog(self) -> None:
        from molecule_editor.crystal.figure_recipe import read_figure_recipe, run_recipe_batch
        from molecule_editor.core.document_io import read_structure_documents

        path, _ = get_open_file_name(self, title="一括出力する結晶図レシピ", file_filter=_RECIPE_FILTER)
        if not path:
            return
        sources, _ = get_open_file_names(self, title="レシピを適用する構造", file_filter="結晶構造とシーン (*.cif *.molevia-scene)")
        if not sources:
            return
        folder = self._choose_export_directory(self, "一括出力先")
        if not folder:
            return
        try:
            recipe = read_figure_recipe(path)
        except (OSError, ValueError) as exc:
            safe_warning(self, "結晶図の一括出力", str(exc))
            return
        targets, load_errors = [], []
        for source in sources:
            try:
                targets.extend(document.molecule for document in read_structure_documents(source))
            except (OSError, ValueError, RuntimeError) as exc:
                load_errors.append({"path": source, "status": "load_failed", "error": str(exc)})
        progress = QtWidgets.QProgressDialog("結晶図レシピを適用しています。", "キャンセル", 0, len(targets), self)
        progress.setWindowModality(QtCore.Qt.WindowModality.WindowModal)
        progress.show()
        try:
            result = run_recipe_batch(recipe, targets, folder, self._export_crystal_recipe_target,
                                      should_cancel=progress.wasCanceled,
                                      on_progress=lambda current, _total: progress.setValue(current), source_errors=load_errors)
        except (OSError, ValueError, RuntimeError) as exc:
            safe_warning(self, "結晶図の一括出力", str(exc))
            return
        finally:
            progress.close()
        lines = [f"{item['name']} — {item['status']}" + (f" / {item['error']}" if item.get("error") else "") for item in result["items"].values()]
        lines.extend(f"{Path(item['path']).name} — {item['error']}" for item in load_errors)
        QtWidgets.QMessageBox.information(self, "結晶図の一括出力結果", "\n".join(lines))

    def _export_crystal_recipe_target(self, mol, application, target: Path) -> None:
        from molecule_editor.crystal.publication_export import CrystalFigureExportSettings
        from molecule_editor.gui.crystal_figure_png import write_crystal_figure_png
        from molecule_editor.gui.molecule_view import VTKMoleculeView

        temporary = copy(mol)
        temporary.metadata = {**mol.metadata, "crystal_figure_state": application.state}
        view = VTKMoleculeView(self)
        view.resize(1000, 760)
        view.show()
        try:
            view.initialize()
            _apply_recipe_view(view, application.view)
            view.set_molecule(temporary, camera_state=application.camera, reset_camera=application.camera is None)
            view.settle_crystal_figure_rendering()
            settings = replace(CrystalFigureExportSettings.from_dict(application.export), view_axis=None)
            write_crystal_figure_png(view, target, settings)
        finally:
            view.close()
            view.deleteLater()
