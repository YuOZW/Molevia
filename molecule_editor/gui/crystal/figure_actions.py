from __future__ import annotations

from copy import deepcopy

from PySide6 import QtGui, QtWidgets
from molecule_editor.gui.crystal.analysis_actions import CrystalAnalysisActionsMixin
from molecule_editor.gui.crystal.external_field_actions import CrystalExternalFieldActionsMixin
from molecule_editor.gui.crystal.geometry_actions import CrystalGeometryActionsMixin
from molecule_editor.gui.crystal.recipe_actions import CrystalRecipeActionsMixin


class CrystalFigureActionsMixin(CrystalGeometryActionsMixin, CrystalRecipeActionsMixin, CrystalExternalFieldActionsMixin,
                               CrystalAnalysisActionsMixin):
    def show_crystal_comparison(self, *, add_current: bool = False, path=None):
        from molecule_editor.gui.crystal_comparison import CrystalComparisonDialog

        dialog = getattr(self, "_crystal_comparison_window", None)
        if dialog is None:
            from PySide6 import QtCore

            dialog = CrystalComparisonDialog(self)
            dialog.setAttribute(QtCore.Qt.WA_DeleteOnClose)
            dialog.destroyed.connect(lambda: setattr(self, "_crystal_comparison_window", None))
            self._crystal_comparison_window = dialog
        dialog.show()
        if path is not None:
            dialog.load(path)
        elif add_current:
            dialog.add_current()
        dialog.raise_()
        return dialog

    def open_crystal_comparison_dialog(self):
        self.show_crystal_comparison().open_dialog()

    def _open_crystal_comparison_paths(self, paths):
        from pathlib import Path

        from molecule_editor.config.constants import CRYSTAL_COMPARISON_SUFFIX

        remaining = []
        for path in paths:
            if Path(path).suffix.lower() != CRYSTAL_COMPARISON_SUFFIX:
                remaining.append(path)
                continue
            from molecule_editor.gui.message_boxes import safe_warning

            try:
                self.show_crystal_comparison(path=path)
            except (ValueError, OSError) as exc:
                safe_warning(self, "結晶比較を開く", str(exc))
        return remaining
    def _crystal_figure_state(self) -> dict:
        from molecule_editor.crystal.figure_state import FIGURE_STATE_KEY

        return deepcopy(self.view.molecule.metadata.get(FIGURE_STATE_KEY) or {})

    def _set_crystal_figure_state(self, state: dict, *, reset_camera: bool = False) -> None:
        from molecule_editor.crystal.figure_state import FIGURE_STATE_KEY

        mol = self.view.molecule
        if state:
            mol.metadata[FIGURE_STATE_KEY] = state
        else:
            mol.metadata.pop(FIGURE_STATE_KEY, None)
        self.view.refresh_scene(reset_camera=reset_camera)
        self._update_actions_enabled()

    def _capture_crystal_figure_layout(self) -> dict:
        mol = self.view.molecule
        metadata = {key: value for key, value in mol.metadata.items() if key not in {"_crystal_figure_undo", "_crystal_figure_redo"}}
        return {"atoms": mol.atoms, "bonds": mol.bonds, "name": mol.name, "comment": mol.comment, "metadata": metadata,
                "view": self._view_settings_for_crystal_scene(), "camera": self.view.camera_state()}

    def _commit_crystal_figure_state(self, state: dict, status: str, *, refresh: bool = True, previous_layout: dict | None = None, reset_camera: bool = False) -> None:
        mol = self.view.molecule
        current = self._crystal_figure_state()
        if current == state and previous_layout is None:
            return
        history = mol.metadata.setdefault("_crystal_figure_undo", [])
        history.append({"state": current, "layout": previous_layout})
        del history[:-30]
        mol.metadata.pop("_crystal_figure_redo", None)
        if refresh:
            self._set_crystal_figure_state(state, reset_camera=reset_camera)
        else:
            mol.metadata["crystal_figure_state"] = state
        if mol.metadata.get("crystal_ellipsoid_outline_status"):
            status += " 大規模な楕円体表示では輪郭線を省略しています。"
        self.statusBar().showMessage(status, 4000)

    def _step_crystal_figure_history(self, *, redo: bool) -> bool:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return False
        undo_key, redo_key = "_crystal_figure_undo", "_crystal_figure_redo"
        source_key, target_key = (redo_key, undo_key) if redo else (undo_key, redo_key)
        history = mol.metadata.get(source_key) or []
        if not history:
            return False
        previous = history.pop()
        layout = previous["layout"]
        live_layout = self._capture_crystal_figure_layout() if layout is not None else None
        mol.metadata.setdefault(target_key, []).append({"state": self._crystal_figure_state(), "layout": live_layout})
        if layout is None:
            self._set_crystal_figure_state(previous["state"])
        else:
            histories = {key: mol.metadata[key] for key in (undo_key, redo_key) if key in mol.metadata}
            mol.atoms, mol.bonds = layout["atoms"], layout["bonds"]
            mol.name, mol.comment = layout["name"], layout["comment"]
            mol.metadata = {**layout["metadata"], **histories}
            self._apply_captured_crystal_scene_view(layout["view"])
            self._refresh_after_crystal_view_mutation(mol, camera_state=layout["camera"])
            self._update_actions_enabled()
        self.statusBar().showMessage("結晶図の表示をやり直しました" if redo else "結晶図の表示を元に戻しました", 3000)
        return True

    def _crystal_figure_target_ids(self, target: str) -> list[str]:
        from molecule_editor.crystal.figure_state import display_instance_ids

        mol = self.view.molecule
        ids = display_instance_ids(mol)
        selected = {i for i in self.view.selected_atoms if 0 <= i < len(ids)}
        records = mol.metadata.get("crystal_instances") or []
        if target == "all":
            selected = set(range(len(ids)))
        elif target in {"molecule", "site", "assembly"} and len(records) == len(ids):
            key = {"molecule": "component_id", "site": "site_index", "assembly": "disorder_assembly"}[target]
            groups = {records[index].get(key) for index in selected}
            groups.discard(None)
            groups.discard(-1)
            selected.update(index for index, record in enumerate(records) if record.get(key) in groups)
        return [ids[index] for index in sorted(selected) if ids[index] is not None]

    def _change_crystal_figure_visibility(self, operation: str) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        state = self._crystal_figure_state()
        selected = self._crystal_figure_target_ids("atoms")
        if operation == "restore":
            for key in ("hidden_instances", "isolated_instances"):
                state.pop(key, None)
        elif not selected:
            self.statusBar().showMessage("原子または分子を選択してください。", 4000)
            return
        elif operation == "isolate":
            state["isolated_instances"] = selected
        else:
            state["hidden_instances"] = sorted(set(state.get("hidden_instances") or ()) | set(selected))
        self._commit_crystal_figure_state(state, "結晶図の原子の可視性を更新しました")

    def _set_crystal_disorder_figure_settings(self, values: dict, status: str) -> None:
        state = self._crystal_figure_state()
        state["disorder"] = dict(values)
        self._commit_crystal_figure_state(state, status)

    def _commit_crystal_label_position(self, label_id: str, offset: list[float]) -> None:
        state = self._crystal_figure_state()
        state.setdefault("label_offsets", {})[label_id] = offset
        self._commit_crystal_figure_state(state, "原子ラベルの位置を固定しました")

    def reset_crystal_label_positions(self) -> None:
        mol = self.view.molecule
        if mol is not None and self._is_crystal_molecule(mol):
            state = self._crystal_figure_state()
            state.pop("label_offsets", None)
            self._commit_crystal_figure_state(state, "原子ラベルを自動配置に戻しました")

    def select_crystal_atoms_by_condition(self) -> None:
        from molecule_editor.crystal.figure_state import crystal_selection_indices

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("結晶の原子を条件で選択")
        form = QtWidgets.QFormLayout(dialog)
        field = QtWidgets.QComboBox(dialog)
        for label, key in (("元素", "element"), ("CIFラベル", "label"), ("分子番号", "component_id"),
                           ("disorder assembly", "disorder_assembly"), ("disorder group", "disorder_group"),
                           ("表示像の番号範囲", "index_range")):
            field.addItem(label, key)
        field.setObjectName("crystal_selection_field")
        value = QtWidgets.QLineEdit(dialog)
        value.setObjectName("crystal_selection_pattern")
        value.setPlaceholderText("O、C*、1-5 など")
        add = QtWidgets.QCheckBox("現在の選択に追加", dialog)
        name = QtWidgets.QLineEdit(dialog)
        name.setObjectName("crystal_selection_name")
        name.setPlaceholderText("空欄では保存しない")
        save_kind = QtWidgets.QComboBox(dialog)
        save_kind.addItem("条件を保存して毎回評価", "condition")
        save_kind.addItem("選択した表示像を固定", "instances")
        form.addRow("検索対象", field)
        form.addRow("条件", value)
        form.addRow(add)
        form.addRow("選択の名前", name)
        form.addRow("保存方法", save_kind)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted or not value.text().strip():
            return
        rule = {"kind": "condition", "field": field.currentData(), "pattern": value.text().strip()}
        try:
            found = crystal_selection_indices(mol, rule)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc), 4000)
            return
        self.view._set_selected_atoms((list(self.view.selected_atoms) if add.isChecked() else []) + found)
        status = f"{len(self.view.selected_atoms)} 原子を選択しました。"
        selection_name = name.text().strip()
        if selection_name:
            if save_kind.currentData() == "instances":
                rule = {"kind": "instances", "instances": self._crystal_figure_target_ids("atoms")}
            state = self._crystal_figure_state()
            state.setdefault("named_selections", {})[selection_name] = rule
            self._commit_crystal_figure_state(state, f"{status} 選択「{selection_name}」を保存しました。")
        else:
            self.statusBar().showMessage(status, 4000)

    def select_saved_crystal_atoms(self) -> None:
        from molecule_editor.crystal.figure_state import crystal_selection_indices

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        groups = self._crystal_figure_state().get("named_selections") or {}
        if not groups:
            self.statusBar().showMessage("保存済みの選択はありません。", 4000)
            return
        name, ok = QtWidgets.QInputDialog.getItem(self, "保存済みの選択", "選択名", sorted(groups), editable=False)
        if ok:
            self.view._set_selected_atoms(crystal_selection_indices(mol, groups[name]))

    def add_crystal_figure_measurement(self) -> None:
        from molecule_editor.crystal.figure_state import build_crystal_measurement

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        try:
            record = build_crystal_measurement(mol, self.view.selected_atoms)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc), 4000)
            return
        state = self._crystal_figure_state()
        measurements = state.setdefault("measurements", [])
        if record not in measurements:
            measurements.append(record)
            self._commit_crystal_figure_state(state, f"測定を図に追加しました。{record['text']}")

    def clear_crystal_figure_measurements(self) -> None:
        mol = self.view.molecule
        if mol is not None and self._is_crystal_molecule(mol):
            state = self._crystal_figure_state()
            state.pop("measurements", None)
            self._commit_crystal_figure_state(state, "図の測定注釈を消去しました")

    def show_unplaced_crystal_labels(self) -> None:
        from molecule_editor.crystal.figure_state import display_instance_ids

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        missing = set(mol.metadata.get("crystal_unplaced_label_ids") or ())
        records = mol.metadata.get("crystal_instances") or []
        names = [f"{record['label']}  {record.get('symmetry_code', '')}" for ident, record in zip(display_instance_ids(mol), records) if ident in missing]
        QtWidgets.QMessageBox.information(self, "自動配置できなかった原子ラベル", "\n".join(names) if names else "未配置のラベルはありません。")

    def show_hidden_crystal_figure_atoms(self) -> None:
        from molecule_editor.crystal.figure_state import display_instance_ids

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        presentation = self.view.crystal_figure_presentation
        records = mol.metadata.get("crystal_instances") or []
        missing = [] if presentation is None else [
            f"{record['label']}  {record.get('symmetry_code', '')}"
            for index, (ident, record) in enumerate(zip(display_instance_ids(mol), records))
            if ident is not None and index not in presentation.visible
        ]
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("非表示の原子")
        layout = QtWidgets.QVBoxLayout(dialog)
        items = QtWidgets.QListWidget(dialog)
        items.addItems(missing or ["非表示の原子はありません。"])
        layout.addWidget(items)
        button = QtWidgets.QPushButton("閉じる", dialog)
        button.clicked.connect(dialog.accept)
        layout.addWidget(button)
        dialog.resize(420, 340)
        dialog.exec()

    def edit_selected_crystal_label(self) -> None:
        from molecule_editor.crystal.figure_state import display_instance_ids, is_crystal_label_mode

        mol = self.view.molecule
        indices = self.view.selected_atoms
        if mol is None or not self._is_crystal_molecule(mol) or len(indices) != 1:
            self.statusBar().showMessage("ラベルを変更する原子を1つ選択してください。", 4000)
            return
        index = indices[0]
        ident = display_instance_ids(mol)[index]
        if ident is None:
            return
        state = self._crystal_figure_state()
        record = mol.metadata["crystal_instances"][index]
        text = str(state.get("label_texts", {}).get(ident, record["label"]))
        value, ok = QtWidgets.QInputDialog.getText(self, "原子ラベルを編集", "図に表示する文字列", text=text)
        if not ok:
            return
        state.setdefault("label_texts", {})[ident] = value
        mode = state.get("label_mode")
        if mode == "selected" or not is_crystal_label_mode(mode):
            state["label_mode"] = "selected"
            state["label_instances"] = sorted(set(state.get("label_instances") or ()) | {ident})
        self._commit_crystal_figure_state(state, "図の原子ラベルを更新しました")

    def show_crystal_figure_measurements(self) -> None:
        from molecule_editor.crystal.figure_state import display_instance_ids

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        state = self._crystal_figure_state()
        measurements = state.get("measurements") or []
        indices = {ident: index for index, ident in enumerate(display_instance_ids(mol)) if ident is not None}
        records = mol.metadata.get("crystal_instances") or []
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("結晶図の測定注釈")
        layout = QtWidgets.QVBoxLayout(dialog)
        items = QtWidgets.QListWidget(dialog)
        for measurement in measurements:
            labels = [records[indices[ident]]["label"] if ident in indices else "未解決" for ident in measurement["instances"]]
            items.addItem(f"{' → '.join(labels)}  {measurement['text']}")
        if not measurements:
            items.addItem("測定注釈はありません。")
        layout.addWidget(items)

        def select_measurement():
            row = items.currentRow()
            if 0 <= row < len(measurements):
                self.view._set_selected_atoms([indices[ident] for ident in measurements[row]["instances"] if ident in indices])

        items.currentItemChanged.connect(select_measurement)
        close = QtWidgets.QPushButton("閉じる", dialog)
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.exec()

    def _set_crystal_figure_hydrogen_override(self, shown: bool) -> None:
        from molecule_editor.crystal.figure_state import display_instance_ids

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        ids = display_instance_ids(mol)
        selected = {ids[i] for i in self.view.selected_atoms if 0 <= i < len(ids) and mol.atoms[i].symbol in {"H", "D"}}
        selected.discard(None)
        if not selected:
            self.statusBar().showMessage("表示を固定するH原子を選択してください。", 4000)
            return
        state = self._crystal_figure_state()
        keep, hide = set(state.get("keep_hydrogens") or ()), set(state.get("hide_hydrogens") or ())
        if shown:
            keep.update(selected)
            hide.difference_update(selected)
        else:
            hide.update(selected)
            keep.difference_update(selected)
        state.update(keep_hydrogens=sorted(keep), hide_hydrogens=sorted(hide))
        self._commit_crystal_figure_state(state, "選択した水素の可視性を固定しました")

    def show_crystal_figure_style_dialog(self) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        state = self._crystal_figure_state()
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("結晶図の表示設定")
        form = QtWidgets.QFormLayout(dialog)
        target = QtWidgets.QComboBox(dialog)
        target.setObjectName("crystal_figure_target")
        for label, key in (("選択した表示像", "atoms"), ("選択を含む分子全体", "molecule"), ("元原子が同じ全表示像", "site"), ("選択を含むdisorder成分", "assembly"), ("全構造", "all")):
            target.addItem(label, key)
        groups = sorted(state.get("named_selections") or {})
        for name in groups:
            target.addItem(f"選択「{name}」", f"named:{name}")
        target.setCurrentIndex(0 if self.view.selected_atoms else target.findData("all"))
        form.addRow("適用先", target)
        representation = QtWidgets.QComboBox(dialog)
        representation.setObjectName("crystal_figure_representation")
        for label, key in (("変更しない", ""), ("球棒", "Ball-and-stick"), ("細線", "Line"), ("空間充填", "VDW"), ("原子変位楕円体", "Ellipsoid"), ("上書きを解除", "reset")):
            representation.addItem(label, key)
        form.addRow("描画形式", representation)
        chosen_color = QtGui.QColor()
        color_button = QtWidgets.QPushButton("変更しない", dialog)

        def choose_color():
            nonlocal chosen_color
            color = QtWidgets.QColorDialog.getColor(chosen_color, dialog, "結晶図の原子色")
            if color.isValid():
                chosen_color = color
                color_button.setText(color.name())

        color_button.clicked.connect(choose_color)
        form.addRow("原子色", color_button)
        size = QtWidgets.QDoubleSpinBox(dialog)
        size.setRange(0, 3)
        size.setDecimals(2)
        size.setSingleStep(0.1)
        size.setSpecialValueText("変更しない")
        size.setSuffix(" 倍")
        form.addRow("球と結合の大きさ", size)
        opacity = QtWidgets.QSpinBox(dialog)
        opacity.setRange(0, 100)
        opacity.setSpecialValueText("変更しない")
        opacity.setSuffix(" %")
        form.addRow("不透明度", opacity)
        hydrogens = QtWidgets.QComboBox(dialog)
        hydrogens.setObjectName("crystal_figure_hydrogens")
        for label, key in (("すべて", "all"), ("すべて隠す", "none"), ("極性H", "polar"), ("選択したH", "selected"), ("手動指定のH", "custom"), ("表示中の接触に参加するH", "displayed_contact_participants")):
            hydrogens.addItem(label, key)
        hydrogens.setCurrentIndex(max(0, hydrogens.findData(state.get("hydrogen_mode", "all"))))
        form.addRow("水素の表示", hydrogens)
        labels = QtWidgets.QComboBox(dialog)
        labels.setObjectName("crystal_figure_label_mode")
        for label, key in (("現在の全体表示設定", ""), ("CIFラベル（非H）", "site"), ("選択した原子のCIFラベル", "selected"),
                           ("金属原子のCIFラベル", "metals"), ("表示中の接触の端点", "contact_endpoints"), ("非表示", "none")):
            labels.addItem(label, key)
        for name in groups:
            labels.addItem(f"選択「{name}」のCIFラベル", f"named:{name}")
        labels.setCurrentIndex(max(0, labels.findData(state.get("label_mode", ""))))
        form.addRow("原子ラベル", labels)
        label_size = QtWidgets.QSpinBox(dialog)
        label_size.setRange(8, 48)
        label_size.setValue(int(state.get("label_size", 14)))
        form.addRow("画面上のラベル文字サイズ", label_size)
        symmetry = QtWidgets.QCheckBox("対称像のCIF対称コードを添える", dialog)
        symmetry.setChecked(bool(state.get("label_symmetry")))
        form.addRow(symmetry)
        configured_color = state.get("label_color")
        if not isinstance(configured_color, (tuple, list)) or len(configured_color) != 3 or not all(type(part) is int and 0 <= part <= 255 for part in configured_color):
            configured_color = (13, 13, 13)
        label_color = QtGui.QColor(*configured_color)
        label_color_button = QtWidgets.QPushButton(label_color.name(), dialog)

        def choose_label_color():
            nonlocal label_color
            color = QtWidgets.QColorDialog.getColor(label_color, dialog, "結晶図のラベル色")
            if color.isValid():
                label_color = color
                label_color_button.setText(color.name())

        label_color_button.clicked.connect(choose_label_color)
        form.addRow("ラベル色", label_color_button)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        chosen = str(representation.currentData())
        scope = str(target.currentData())
        rgb = list(chosen_color.getRgb()[:3]) if chosen_color.isValid() else None
        style_values = {key: value for key, value in (
            ("color", rgb), ("size", size.value() if size.value() >= 0.10 else None),
            ("opacity", opacity.value() / 100 if opacity.value() >= 5 else None),
        ) if value is not None}
        targets = [] if scope.startswith("named:") else self._crystal_figure_target_ids(scope)
        if scope.startswith("named:") and (chosen or style_values):
            overrides = state.setdefault("named_styles", {}).setdefault(scope.removeprefix("named:"), {})
            overrides.update(style_values)
            if chosen == "reset":
                overrides.pop("style", None)
            elif chosen:
                overrides["style"] = chosen
            chosen = ""
        if targets:
            for singular, plural in (("color", "colors"), ("size", "sizes"), ("opacity", "opacities")):
                if singular in style_values:
                    state.setdefault(plural, {}).update(dict.fromkeys(targets, style_values[singular]))
        if chosen and scope == "all":
            state.pop("styles", None)
            if chosen == "reset":
                state.pop("base_style", None)
            else:
                state["base_style"] = chosen
        elif chosen:
            overrides = state.setdefault("styles", {})
            for ident in targets:
                if chosen == "reset":
                    overrides.pop(ident, None)
                else:
                    overrides[ident] = chosen
        state["hydrogen_mode"] = str(hydrogens.currentData())
        state["label_mode"] = str(labels.currentData())
        state["label_size"] = int(label_size.value())
        state["label_color"] = list(label_color.getRgb()[:3])
        state["label_symmetry"] = symmetry.isChecked()
        if state["hydrogen_mode"] == "selected":
            state["selected_hydrogens"] = self._crystal_figure_target_ids("atoms")
        if state["hydrogen_mode"] == "displayed_contact_participants" and "contact_types" not in state:
            state["contact_types"] = [kind for attribute, kind in (
                ("hbond", "hbond"), ("short_contact", "short_contact"), ("halogen", "halogen_bond"),
                ("pi", "pi_pi"), ("ch_pi", "ch_pi"), ("custom_contact", "custom_contact"),
            ) if getattr(self.view, f"crystal_{attribute}_visible")]
        if state["label_mode"] == "selected":
            state["label_instances"] = self._crystal_figure_target_ids("atoms")
        self._apply_crystal_figure_contact_state(state, "結晶図の表示設定を更新しました")

    def apply_crystal_figure_preset(self, preset: str) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        state = self._crystal_figure_state()
        selected = self._crystal_figure_target_ids("atoms")
        previous_layout = self._capture_crystal_figure_layout() if preset in {"structure", "molecule", "packing", "interaction"} else None
        if preset in {"structure", "molecule"} and mol.metadata.get("crystal_display_mode") != "complete_asymmetric_molecules":
            from molecule_editor.crystal.packing import apply_crystal_view_to_molecule

            try:
                apply_crystal_view_to_molecule(mol, "complete_asymmetric_molecules")
            except ValueError as exc:
                self.statusBar().showMessage(str(exc), 5000)
                return
            self._refresh_after_crystal_view_mutation(mol, reset_camera=True)
        if preset == "structure":
            state.update(base_style="Ball-and-stick", styles={}, hydrogen_mode="all", label_mode="selected", label_instances=selected, contact_types=[])
        elif preset == "molecule":
            state.update(base_style="Ellipsoid", styles={}, hydrogen_mode="all", label_mode="site", contact_types=[])
            state["show_crystal_axes"] = False
            self.view.set_crystal_cell_visible(False)
            self._set_camera_projection_mode("Orthographic")
        elif preset == "disorder":
            state.update(base_style="Ball-and-stick", styles={}, hydrogen_mode="all", label_mode="site")
            self._commit_crystal_figure_state(state, "成分とdisorderを確認する表示に切り替えました")
            self.show_crystal_disorder_filter_dialog()
            return
        elif preset == "center":
            center = self._crystal_figure_target_ids("molecule")
            if not center:
                self.statusBar().showMessage("中心分子を選択してください。", 4000)
                return
            state.update(base_style="Line", styles=dict.fromkeys(center, "Ellipsoid"), label_mode="selected", label_instances=center)
        elif preset == "packing":
            try:
                from molecule_editor.crystal.packing import apply_crystal_view_to_molecule

                if mol.metadata.get("crystal_display_mode") not in {"packing_fractional", "packing_custom", "packing_1x1x1", "packing_2x2x2", "packing_3x3x3", "unit_cell"}:
                    apply_crystal_view_to_molecule(mol, "unit_cell")
                    self._refresh_after_crystal_view_mutation(mol, reset_camera=True)
                self.view.set_crystal_cell_visible(True)
                self.view_crystal_along_axis("b")
            except (ValueError, AttributeError) as exc:
                self.statusBar().showMessage(str(exc), 5000)
                return
            state.update(base_style="Line", styles={}, hydrogen_mode="none", label_mode="none", show_crystal_axes=True)
        elif preset == "interaction":
            state.update(base_style="Ball-and-stick", styles={}, hydrogen_mode="displayed_contact_participants",
                         label_mode="none", contact_types=["hbond", "short_contact"], show_crystal_axes=False)
            state.pop("contact_ids", None)
            self._apply_crystal_figure_contact_state(state, "結晶図のプリセットを適用しました", previous_layout=previous_layout)
            return
        else:
            return
        self._commit_crystal_figure_state(state, "結晶図のプリセットを適用しました", previous_layout=previous_layout,
                                          reset_camera=preset in {"molecule", "packing"})
        self._sync_crystal_actions(mol)

    def show_crystal_figure_neighborhood_dialog(self) -> None:
        if not self.view.selected_atoms:
            self.statusBar().showMessage("中心分子を選択してください。", 4000)
            return
        radius, ok = QtWidgets.QInputDialog.getDouble(self, "中心分子の近傍を生成", "表示半径 / Å", 5.0, 0.1, 50.0, 1)
        if ok:
            self.generate_crystal_figure_neighborhood(radius)

    def generate_crystal_figure_neighborhood(self, radius: float) -> int:
        from molecule_editor.crystal.figure_state import display_instance_ids
        from molecule_editor.gui.crystal_packing_jobs import start_crystal_environment_job

        mol = self.view.molecule
        selected = list(self.view.selected_atoms)
        center_ids = set(self._crystal_figure_target_ids("atoms"))
        if not selected or not center_ids or not self._is_crystal_molecule(mol):
            raise ValueError("近傍探索の中心分子を選択してください。")
        previous_layout = self._capture_crystal_figure_layout()

        def emphasize_center(updated):
            ids = display_instance_ids(updated)
            components = updated.metadata.get("crystal_component_ids") or []
            center_groups = {component for ident, component in zip(ids, components) if ident in center_ids}
            center = [ident for ident, component in zip(ids, components) if ident is not None and component in center_groups]
            if not center:
                self.statusBar().showMessage("近傍表示の中心分子を特定できませんでした。", 5000)
                return
            state = self._crystal_figure_state()
            state.update(base_style="Line", styles=dict.fromkeys(center, "Ellipsoid"), hydrogen_mode="all",
                         label_mode="selected", label_instances=center, show_crystal_axes=False)
            for key in ("contact_types", "contact_ids", "isolated_instances"):
                state.pop(key, None)
            self.view.set_crystal_cell_visible(False)
            self._commit_crystal_figure_state(state, "中心分子と近傍の表示を設定しました", refresh=False, previous_layout=previous_layout)

        return start_crystal_environment_job(self, mol, selected, radius=float(radius), fit_camera=True, on_commit=emphasize_center)

    def show_crystal_figure_contacts_dialog(self) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        state = self._crystal_figure_state()
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("結晶図に表示する接触")
        form = QtWidgets.QFormLayout(dialog)
        active = state.get("contact_types", ["hbond"])
        checks = {}
        for kind, label in (("hbond", "水素結合とD···A近接"), ("short_contact", "分子間短接触"), ("halogen_bond", "ハロゲン結合候補"), ("pi_pi", "π–π接触候補"), ("ch_pi", "C–H···π接触候補"), ("custom_contact", "ユーザー指定の接触")):
            check = QtWidgets.QCheckBox(label, dialog)
            check.setChecked(kind in active)
            form.addRow(check)
            checks[kind] = check
        source = QtWidgets.QComboBox(dialog)
        source.addItem("すべて", None)
        source.addItem("CIFに報告された接触", ["cif_reported"])
        source.addItem("幾何条件による候補", ["geometry_candidate"])
        source.setCurrentIndex(max(0, source.findData(state.get("contact_sources"))))
        form.addRow("根拠", source)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        state["contact_types"] = [kind for kind, check in checks.items() if check.isChecked()]
        state["contact_sources"] = source.currentData()
        state.pop("contact_ids", None)
        self._apply_crystal_figure_contact_state(state, "図に表示する接触を更新しました")

    def _apply_crystal_figure_contact_state(self, state: dict, status: str, *, previous_layout: dict | None = None) -> None:
        from molecule_editor.crystal.figure_state import cached_crystal_figure_contacts

        mol = self.view.molecule
        types = set(state.get("contact_types") or ())
        criteria = state.get("contact_criteria") or {}

        def commit(_updated):
            fit_camera = previous_layout is not None and self.view.camera_state() == previous_layout["camera"]
            if previous_layout is not None:
                self.view.set_crystal_cell_visible(False)
            self._commit_crystal_figure_state(state, status, previous_layout=previous_layout, reset_camera=fit_camera)
            self._sync_crystal_actions(mol)

        if len(mol.atoms) > 2000 and types - {"custom_contact"} and cached_crystal_figure_contacts(mol, types, criteria=criteria) is None:
            from molecule_editor.gui.crystal_packing_jobs import start_crystal_contact_analysis_job

            start_crystal_contact_analysis_job(self, mol, types, criteria=criteria, on_commit=commit)
        else:
            commit(mol)
