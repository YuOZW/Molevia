"""Crystal geometry actions sharing the existing figure state and undo path."""

from __future__ import annotations

import json

from PySide6 import QtWidgets


class CrystalGeometryActionsMixin:
    def add_crystal_geometry_annotation(self, kind: str = "plane") -> None:
        from molecule_editor.crystal.figure_geometry import build_geometry_annotation

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        selected = list(self.view.selected_atoms)
        provenance = getattr(self, "_crystal_ring_selection", None)
        source = "bond_graph_5_6_cycle_and_planarity" if provenance == selected else "manual"
        try:
            state = self._crystal_figure_state()
            annotations = state.setdefault("geometry_annotations", [])
            record = build_geometry_annotation(mol, selected, kind=kind, name=f"{kind} {len(annotations) + 1}", provenance=source)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc), 5000)
            return
        annotations.append(record)
        self._commit_crystal_figure_state(state, record["text"])

    def compare_crystal_geometry_planes(self, *, twist: bool = False) -> None:
        from molecule_editor.crystal.figure_geometry import build_plane_comparison

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        state = self._crystal_figure_state()
        planes = [record for record in state.get("geometry_annotations", ()) if record.get("kind") == "plane"]
        if len(planes) < 2:
            self.statusBar().showMessage("比較する2つの原子集合を選び、平面注釈を追加してください。", 5000)
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("投影twist" if twist else "平面と配向を比較")
        layout = QtWidgets.QFormLayout(dialog)
        fields = []
        for row, label in enumerate(("基準平面", "比較平面")):
            field = QtWidgets.QComboBox(dialog)
            field.setObjectName(f"crystal_geometry_plane_{row}")
            for index, record in enumerate(planes):
                field.addItem(record.get("name") or str(index + 1), index)
            field.setCurrentIndex(row)
            layout.addRow(label, field)
            fields.append(field)
        note = "投影twistは各集合の最初の2原子が作る有向軸を基準平面へ投影します。" if twist else "面間角は法線の符号によらない0〜90°で、herringbone角にもこの規約を使います。"
        layout.addRow(QtWidgets.QLabel(note, dialog))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        first, second = (planes[field.currentIndex()] for field in fields)
        if first is second:
            self.statusBar().showMessage("異なる2つの平面を選択してください。", 4000)
            return
        record = build_plane_comparison(mol, first, second, name=f"{first['name']} / {second['name']}", twist=twist)
        state.setdefault("geometry_annotations", []).append(record)
        self._commit_crystal_figure_state(state, record["text"])

    def select_crystal_geometry_ring(self) -> None:
        from molecule_editor.crystal.figure_geometry import automatic_ring_groups
        from molecule_editor.crystal.figure_state import crystal_selection_indices

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        rings = automatic_ring_groups(mol)
        if not rings:
            self.statusBar().showMessage("結合グラフと平面性の条件に合う5〜6員環がありません。手動で原子を選択できます。", 5000)
            return
        names = [f"{ring['name']}  ({len(ring['instances'])} atoms)" for ring in rings]
        name, ok = QtWidgets.QInputDialog.getItem(self, "環の原子を選択", "結合グラフと平面性による候補（芳香族性は未確定）", names, editable=False)
        if ok:
            ring = rings[names.index(name)]
            indices = crystal_selection_indices(mol, {"kind": "instances", "instances": ring["instances"]})
            self.view._set_selected_atoms(indices)
            self._crystal_ring_selection = indices

    def show_crystal_geometry_annotations(self) -> None:
        from molecule_editor.crystal.figure_geometry import evaluate_geometry_annotation

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        state = self._crystal_figure_state()
        records = state.get("geometry_annotations") or []
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("結晶の幾何注釈")
        layout = QtWidgets.QVBoxLayout(dialog)
        items = QtWidgets.QListWidget(dialog)
        evaluated = [evaluate_geometry_annotation(mol, record) for record in records]
        for record in evaluated:
            items.addItem(record["text"])
        layout.addWidget(items)
        details = QtWidgets.QPlainTextEdit(dialog)
        details.setReadOnly(True)
        layout.addWidget(details)

        def select():
            row = items.currentRow()
            if 0 <= row < len(evaluated):
                record = evaluated[row]
                self.view._set_selected_atoms([index for group in record.get("resolved_indices", ()) for index in group])
                fields = {key: record[key] for key in ("definition", "twist_definition", "units", "status", "values", "groups") if key in record}
                details.setPlainText(json.dumps(fields, ensure_ascii=False, indent=2))

        def remove():
            row = items.currentRow()
            if 0 <= row < len(records):
                records.pop(row)
                state["geometry_annotations"] = records
                self._commit_crystal_figure_state(state, "選択した幾何注釈を削除しました。")
                dialog.accept()

        items.currentRowChanged.connect(select)
        delete = QtWidgets.QPushButton("選択した注釈を削除", dialog)
        delete.clicked.connect(remove)
        layout.addWidget(delete)
        close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close, parent=dialog)
        close.rejected.connect(dialog.reject)
        layout.addWidget(close)
        if evaluated:
            items.setCurrentRow(0)
        dialog.resize(760, 520)
        dialog.exec()

    def show_crystal_candidate_criteria_dialog(self) -> None:
        from molecule_editor.crystal.analysis import default_contact_criteria

        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        state = self._crystal_figure_state()
        criteria = default_contact_criteria(state.get("contact_criteria"))
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("π・ハロゲン接触の候補条件")
        form = QtWidgets.QFormLayout(dialog)
        fields = {}
        for family, key, label, low, high in (
            ("pi_pi", "min_centroid_distance", "π 重心距離の下限 / Å", 0, 20),
            ("pi_pi", "max_centroid_distance", "π 重心距離の上限 / Å", 0, 20),
            ("pi_pi", "max_plane_angle", "π 面間角の上限 / °", 0, 90),
            ("pi_pi", "max_normal_distance", "π 法線成分の上限 / Å", 0, 20),
            ("pi_pi", "max_slip", "π 面内ずれの上限 / Å", 0, 20),
            ("halogen_bond", "vdw_tolerance", "ハロゲン vdW半径和への加算 / Å", -1, 5),
            ("halogen_bond", "min_angle", "D–X···A角の下限 / °", 0, 180),
        ):
            spin = QtWidgets.QDoubleSpinBox(dialog)
            spin.setObjectName(f"crystal_candidate_{key}")
            spin.setRange(low, high)
            spin.setValue(criteria[family][key])
            form.addRow(label, spin)
            fields[family, key] = spin
        form.addRow(QtWidgets.QLabel("π環は結合グラフと平面性で選びます。直接結合・局所disorderの排他対を除外します。", dialog))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        for (family, key), field in fields.items():
            criteria[family][key] = field.value()
        if criteria["pi_pi"]["min_centroid_distance"] > criteria["pi_pi"]["max_centroid_distance"]:
            self.statusBar().showMessage("重心距離の下限と上限を確認してください。", 4000)
            return
        state["contact_criteria"] = criteria
        self._apply_crystal_figure_contact_state(state, "接触候補の条件を更新しました。")
