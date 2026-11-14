from __future__ import annotations

"""GRRM17-specific widgets for the calculation setup dialog."""

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.grrm17_options import grrm17_option_spec, grrm17_option_specs_for_job, normalize_grrm17_option


class Grrm17TabMixin:
    def _create_grrm_job_box(self) -> QtWidgets.QGroupBox:
        self.grrm_job_box = QtWidgets.QGroupBox("GRRM17 ジョブ必須入力")
        form = QtWidgets.QFormLayout(self.grrm_job_box); form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        self.grrm_required_hint = QtWidgets.QLabel()
        self.grrm_required_hint.setWordWrap(True)
        self._grrm_required_rows: dict[str, tuple[QtWidgets.QWidget, QtWidgets.QWidget]] = {}

        self.grrm_nfault_check = QtWidgets.QCheckBox("NFault"); self.grrm_nfault_check.setChecked(True)
        self.grrm_nfault_spin = QtWidgets.QSpinBox(); self.grrm_nfault_spin.setRange(1, 1000000); self.grrm_nfault_spin.setValue(10)
        self.grrm_nsample_check = QtWidgets.QCheckBox("NSample")
        self.grrm_nsample_spin = QtWidgets.QSpinBox(); self.grrm_nsample_spin.setRange(1, 1000000)
        for name, label, check, spin in (("nfault", "停止条件", self.grrm_nfault_check, self.grrm_nfault_spin), ("nsample", "サンプル数", self.grrm_nsample_check, self.grrm_nsample_spin)):
            holder = QtWidgets.QWidget()
            row = QtWidgets.QHBoxLayout(holder); row.setContentsMargins(0, 0, 0, 0); row.addWidget(check); row.addWidget(spin); row.addStretch(1)
            self._add_grrm_required_row(form, name, label, holder)
        self.grrm_reactant_edit = QtWidgets.QPlainTextEdit(); self.grrm_reactant_edit.setMaximumHeight(88); self.grrm_reactant_edit.setPlaceholderText("初期構造と同じ原子数・元素順で入力: Element x y z")
        self._add_grrm_required_row(form, "reactant", "Reactant座標", self.grrm_reactant_edit)
        self.grrm_infile_edit = QtWidgets.QLineEdit(); self.grrm_infile_edit.setPlaceholderText("前ジョブ名（拡張子なし）")
        self._add_grrm_required_row(form, "infile", "%infile", self.grrm_infile_edit)
        form.addRow(self.grrm_required_hint)

        # These remain available for compatible jobs, but are not mandatory.
        self.grrm_max_path_check = QtWidgets.QCheckBox("MaxPATH")
        self.grrm_max_path_spin = QtWidgets.QSpinBox(); self.grrm_max_path_spin.setRange(1, 1000000)
        self.grrm_find_udc_check = QtWidgets.QCheckBox("SC=FindUDC"); self.grrm_no_bond_rearrange_check = QtWidgets.QCheckBox("NoBondRearrange")
        return self.grrm_job_box

    def _create_grrm_add_interaction_box(self) -> QtWidgets.QGroupBox:
        self.grrm_add_interaction_box = QtWidgets.QGroupBox("Add Interaction設定")
        form = QtWidgets.QFormLayout(self.grrm_add_interaction_box); form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        self.grrm_add_interaction_check = QtWidgets.QCheckBox("Add Interactionを出力する")
        self.grrm_add_interaction_hint = QtWidgets.QLabel(); self.grrm_add_interaction_hint.setWordWrap(True)
        self._grrm_add_interaction_rows: dict[str, tuple[QtWidgets.QWidget, QtWidgets.QWidget]] = {}
        form.addRow(self.grrm_add_interaction_check)
        self.grrm_gamma_spin = QtWidgets.QSpinBox(); self.grrm_gamma_spin.setRange(1, 1000000); self.grrm_gamma_spin.setValue(1000); self.grrm_gamma_spin.setSuffix(" kJ/mol"); self.grrm_gamma_spin.setFixedWidth(150)
        self.grrm_gamma_set_check = QtWidgets.QCheckBox("set")
        self.grrm_gamma_set_spin = QtWidgets.QSpinBox(); self.grrm_gamma_set_spin.setRange(1, 1000000); self.grrm_gamma_set_spin.setValue(100); self.grrm_gamma_set_spin.setSuffix(" kJ/mol"); self.grrm_gamma_set_spin.setFixedWidth(150); self.grrm_gamma_set_spin.setEnabled(False)
        gamma_row = QtWidgets.QWidget(); gamma_layout = QtWidgets.QHBoxLayout(gamma_row); gamma_layout.setContentsMargins(0, 0, 0, 0); gamma_layout.setSpacing(6); gamma_layout.addWidget(self.grrm_gamma_spin); gamma_layout.addWidget(self.grrm_gamma_set_check); gamma_layout.addWidget(self.grrm_gamma_set_spin); gamma_layout.addStretch(1); self._add_grrm_add_interaction_row(form, "gamma", "GAMMA", gamma_row)
        self.grrm_gamma_set_check.toggled.connect(self._set_grrm_gamma_set_enabled)
        self.grrm_target_edit = QtWidgets.QLineEdit(); self.grrm_target_edit.setPlaceholderText("例: 1,4,10-12")
        target_row = QtWidgets.QWidget(); target_layout = QtWidgets.QHBoxLayout(target_row); target_layout.setContentsMargins(0, 0, 0, 0); target_layout.addWidget(self.grrm_target_edit, 1)
        target_button = QtWidgets.QPushButton("選択原子を反映"); target_button.clicked.connect(lambda: self._set_grrm_line_edit_from_selection(self.grrm_target_edit)); target_layout.addWidget(target_button)
        self._add_grrm_add_interaction_row(form, "target", "Target原子", target_row)
        self.grrm_part_numbers_edit = QtWidgets.QLineEdit(self.grrm_add_interaction_box); self.grrm_part_numbers_edit.hide()
        self.grrm_parts_table = QtWidgets.QTableWidget(0, 2); self.grrm_parts_table.setHorizontalHeaderLabels(["part", "原子番号"]); self.grrm_parts_table.horizontalHeader().setStretchLastSection(True); self.grrm_parts_table.setMaximumHeight(130)
        self.grrm_add_part_button = QtWidgets.QPushButton("partを追加"); self.grrm_remove_part_button = QtWidgets.QPushButton("選択partを削除")
        self.grrm_add_part_button.clicked.connect(lambda _checked=False: self._add_grrm_part_row()); self.grrm_remove_part_button.clicked.connect(self._remove_grrm_part_rows)
        part_row = QtWidgets.QWidget(); part_layout = QtWidgets.QVBoxLayout(part_row); part_layout.setContentsMargins(0, 0, 0, 0); part_layout.addWidget(self.grrm_parts_table)
        part_buttons = QtWidgets.QHBoxLayout(); part_buttons.addWidget(self.grrm_add_part_button); part_buttons.addWidget(self.grrm_remove_part_button); part_buttons.addStretch(1); part_layout.addLayout(part_buttons)
        part_hint = QtWidgets.QLabel("MC-AFIRでは全原子をいずれかのpartへ割り当ててください。"); part_hint.setWordWrap(True); part_layout.addWidget(part_hint)
        self._add_grrm_add_interaction_row(form, "parts", "part番号", part_row)
        # Keep these invisible compatibility fields parented to the group.  Old
        # saved settings and tests still populate them when no table rows exist.
        self.grrm_fragment_1_edit = QtWidgets.QLineEdit(self.grrm_add_interaction_box)
        self.grrm_fragment_2_edit = QtWidgets.QLineEdit(self.grrm_add_interaction_box)
        self.grrm_fragment_1_edit.hide()
        self.grrm_fragment_2_edit.hide()
        self.grrm_fragments_table = QtWidgets.QTableWidget(0, 2); self.grrm_fragments_table.setHorizontalHeaderLabels(["Fragment", "原子番号"]); self.grrm_fragments_table.horizontalHeader().setStretchLastSection(True); self.grrm_fragments_table.setMaximumHeight(130)
        self.grrm_add_fragment_button = QtWidgets.QPushButton("Fragmentを追加")
        self.grrm_remove_fragment_button = QtWidgets.QPushButton("選択Fragmentを削除")
        self.grrm_add_fragment_button.clicked.connect(lambda _checked=False: self._add_grrm_fragment_row()); self.grrm_remove_fragment_button.clicked.connect(self._remove_grrm_fragment_rows)
        fragments_widget = QtWidgets.QWidget(); fragments_layout = QtWidgets.QVBoxLayout(fragments_widget); fragments_layout.setContentsMargins(0, 0, 0, 0); fragments_layout.addWidget(self.grrm_fragments_table)
        fragments_buttons = QtWidgets.QHBoxLayout(); fragments_buttons.addWidget(self.grrm_add_fragment_button); fragments_buttons.addWidget(self.grrm_remove_fragment_button); fragments_buttons.addStretch(1); fragments_layout.addLayout(fragments_buttons)
        self._add_grrm_add_interaction_row(form, "fragments", "Fragments", fragments_widget)
        self.grrm_interaction_pairs_edit = QtWidgets.QPlainTextEdit(); self.grrm_interaction_pairs_edit.setMaximumHeight(64); self.grrm_interaction_pairs_edit.setPlaceholderText("力を掛けるFragment対（1行ごと）。例: 1 2   /   1 2 -")
        self._add_grrm_add_interaction_row(form, "pairs", "力ペア", self.grrm_interaction_pairs_edit)
        form.addRow(self.grrm_add_interaction_hint)
        self._add_grrm_part_row(tuple(range(1, len(getattr(self.molecule, "atoms", ()) or ()) + 1))); self._add_grrm_part_row()
        self._add_grrm_fragment_row(); self._add_grrm_fragment_row()
        self.grrm_add_interaction_check.toggled.connect(self._refresh_grrm_add_interaction_inputs)
        self.grrm_nfault_check.toggled.connect(lambda checked: self._enforce_grrm_mc_stop_choice("nfault", checked))
        self.grrm_nsample_check.toggled.connect(lambda checked: self._enforce_grrm_mc_stop_choice("nsample", checked))
        return self.grrm_add_interaction_box

    def _enforce_grrm_mc_stop_choice(self, selected: str, checked: bool) -> None:
        if not checked:
            other = self.grrm_nsample_check if selected == "nfault" else self.grrm_nfault_check
            if not other.isChecked():
                current = self.grrm_nfault_check if selected == "nfault" else self.grrm_nsample_check
                current.blockSignals(True); current.setChecked(True); current.blockSignals(False)
            return
        other = self.grrm_nsample_check if selected == "nfault" else self.grrm_nfault_check
        other.blockSignals(True); other.setChecked(False); other.blockSignals(False)

    def _selected_grrm_atom_numbers(self) -> tuple[int, ...]:
        parent = self.parent()
        view = None
        while parent is not None and view is None:
            view = getattr(parent, "view", None)
            parent = parent.parent() if hasattr(parent, "parent") else None
        selected = getattr(view, "selected_atoms", ()) or ()
        count = len(getattr(self.molecule, "atoms", ()) or ())
        return tuple(sorted({int(index) + 1 for index in selected if 0 <= int(index) < count}))

    def _grrm_view(self):
        parent = self.parent()
        while parent is not None:
            view = getattr(parent, "view", None)
            if view is not None:
                return view
            parent = parent.parent() if hasattr(parent, "parent") else None
        return None

    def _highlight_grrm_atoms(self, atom_numbers: tuple[int, ...]) -> None:
        indices = [number - 1 for number in atom_numbers if number > 0]
        view = self._grrm_view()
        if view is None or not indices:
            self.grrm_add_interaction_hint.setText("確認する原子を入力してください。")
            return
        if hasattr(view, "_set_selected_atoms"):
            view._set_selected_atoms(indices, emit=True)
        else:
            view.selected_atoms = indices
        self.grrm_add_interaction_hint.setText("指定した原子を分子ビューでハイライトしました。")

    def _set_grrm_line_edit_from_selection(self, edit: QtWidgets.QLineEdit) -> None:
        selected = self._selected_grrm_atom_numbers()
        if selected:
            edit.setText(self._format_grrm_atom_numbers(selected))
            self.grrm_add_interaction_hint.setText("分子ビューで選択中の原子を反映しました。")
        else:
            self.grrm_add_interaction_hint.setText("分子ビューで原子を選択してから実行してください。")

    def _set_grrm_gamma_set_enabled(self, enabled: bool) -> None:
        self.grrm_gamma_set_spin.setEnabled(enabled)
        self._on_grrm_options_edited()

    @staticmethod
    def _format_grrm_atom_numbers(atom_numbers: tuple[int, ...] | list[int]) -> str:
        values = sorted({int(number) for number in atom_numbers})
        ranges: list[str] = []
        start = end = None
        for number in values:
            if start is None:
                start = end = number
            elif number == end + 1:
                end = number
            else:
                ranges.append(str(start) if start == end else f"{start}-{end}")
                start = end = number
        if start is not None:
            ranges.append(str(start) if start == end else f"{start}-{end}")
        return ",".join(ranges)

    def _add_grrm_fragment_row(self, atoms: tuple[int, ...] = ()) -> None:
        # ``QPushButton.clicked`` supplies a bool.  The button connection
        # deliberately discards it, while this guard keeps direct callers safe.
        if isinstance(atoms, bool):
            atoms = ()
        row = self.grrm_fragments_table.rowCount(); self.grrm_fragments_table.insertRow(row)
        name = QtWidgets.QTableWidgetItem(f"Fragm.{row + 1}"); name.setFlags(name.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
        atoms_edit = QtWidgets.QLineEdit(self._format_grrm_atom_numbers(atoms)); atoms_edit.setPlaceholderText("例: 1,2")
        atoms_edit.textChanged.connect(self._on_grrm_options_edited)
        atoms_edit.editingFinished.connect(lambda current_row=row: self._normalize_grrm_fragment_row(current_row))
        pick_button = QtWidgets.QPushButton("選択原子を反映"); pick_button.clicked.connect(lambda _checked=False, current_row=row: self._assign_selected_atoms_to_grrm_fragment(current_row))
        highlight_button = QtWidgets.QPushButton("確認"); highlight_button.clicked.connect(lambda: self._highlight_grrm_atoms(self._parse_grrm_indices(atoms_edit.text())))
        cell = QtWidgets.QWidget(); cell_layout = QtWidgets.QHBoxLayout(cell); cell_layout.setContentsMargins(0, 0, 0, 0); cell_layout.addWidget(atoms_edit, 1); cell_layout.addWidget(pick_button); cell_layout.addWidget(highlight_button)
        self.grrm_fragments_table.setItem(row, 0, name); self.grrm_fragments_table.setCellWidget(row, 1, cell)

    def _grrm_fragment_edit(self, row: int) -> QtWidgets.QLineEdit | None:
        cell = self.grrm_fragments_table.cellWidget(row, 1)
        return cell.findChild(QtWidgets.QLineEdit) if cell is not None else None

    def _assign_selected_atoms_to_grrm_fragment(self, row: int) -> None:
        selected = self._selected_grrm_atom_numbers()
        if not selected:
            self.grrm_add_interaction_hint.setText("分子ビューで原子を選択してから実行してください。")
            return
        edit = self._grrm_fragment_edit(row)
        current = self._parse_grrm_indices(edit.text()) if edit is not None else ()
        self._assign_grrm_fragment_atoms(row, tuple(sorted(set(current) | set(selected))))

    def _normalize_grrm_fragment_row(self, row: int) -> None:
        edit = self._grrm_fragment_edit(row)
        if edit is not None:
            self._assign_grrm_fragment_atoms(row, self._parse_grrm_indices(edit.text()))

    def _assign_grrm_fragment_atoms(self, row: int, atoms: tuple[int, ...]) -> None:
        count = len(getattr(self.molecule, "atoms", ()) or ())
        assigned = tuple(sorted({atom for atom in atoms if 1 <= atom <= count}))
        for other_row in range(self.grrm_fragments_table.rowCount()):
            edit = self._grrm_fragment_edit(other_row)
            if edit is None:
                continue
            current = set(self._parse_grrm_indices(edit.text()))
            if other_row == row:
                current = set(assigned)
            else:
                current.difference_update(assigned)
            edit.setText(self._format_grrm_atom_numbers(sorted(current)))
        self.grrm_add_interaction_hint.setText("Fragment間の重複を除きました。")
        self.update_input_text()

    def _remove_grrm_fragment_rows(self) -> None:
        rows = sorted({index.row() for index in self.grrm_fragments_table.selectedIndexes()}, reverse=True)
        if rows and self.grrm_fragments_table.rowCount() - len(rows) < 2:
            self.grrm_add_interaction_hint.setText("Fragmentは2個未満にできません。")
            return
        for row in rows:
            self.grrm_fragments_table.removeRow(row)
        for row in range(self.grrm_fragments_table.rowCount()):
            item = self.grrm_fragments_table.item(row, 0)
            if item is None:
                item = QtWidgets.QTableWidgetItem()
                item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                self.grrm_fragments_table.setItem(row, 0, item)
            item.setText(f"Fragm.{row + 1}")
        self.update_input_text()

    def _add_grrm_part_row(self, atoms: tuple[int, ...] = ()) -> None:
        if isinstance(atoms, bool):
            atoms = ()
        row = self.grrm_parts_table.rowCount(); self.grrm_parts_table.insertRow(row)
        atoms_edit = QtWidgets.QLineEdit(self._format_grrm_atom_numbers(atoms)); atoms_edit.setPlaceholderText("例: 1,2"); atoms_edit.textChanged.connect(self._on_grrm_options_edited)
        atoms_edit.editingFinished.connect(lambda current_row=row: self._normalize_grrm_part_row(current_row))
        pick_button = QtWidgets.QPushButton("選択原子を反映"); pick_button.clicked.connect(lambda _checked=False, current_row=row: self._assign_selected_atoms_to_grrm_part(current_row))
        highlight_button = QtWidgets.QPushButton("確認"); highlight_button.clicked.connect(lambda: self._highlight_grrm_atoms(self._parse_grrm_indices(atoms_edit.text())))
        cell = QtWidgets.QWidget(); layout = QtWidgets.QHBoxLayout(cell); layout.setContentsMargins(0, 0, 0, 0); layout.addWidget(atoms_edit, 1); layout.addWidget(pick_button); layout.addWidget(highlight_button)
        label = QtWidgets.QTableWidgetItem(f"part {row + 1}"); label.setFlags(label.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
        self.grrm_parts_table.setItem(row, 0, label); self.grrm_parts_table.setCellWidget(row, 1, cell)

    def _remove_grrm_part_rows(self) -> None:
        rows = sorted({index.row() for index in self.grrm_parts_table.selectedIndexes()}, reverse=True)
        if rows and self.grrm_parts_table.rowCount() - len(rows) < 2:
            self.grrm_add_interaction_hint.setText("MC-AFIRのpartは2個未満にできません。")
            return
        for row in rows:
            self.grrm_parts_table.removeRow(row)
        for row in range(self.grrm_parts_table.rowCount()):
            item = self.grrm_parts_table.item(row, 0)
            if item is not None:
                item.setText(f"part {row + 1}")
        self.update_input_text()

    def _grrm_part_edit(self, row: int) -> QtWidgets.QLineEdit | None:
        cell = self.grrm_parts_table.cellWidget(row, 1)
        return cell.findChild(QtWidgets.QLineEdit) if cell is not None else None

    def _initialize_grrm_parts_from_molecule(self) -> None:
        """Populate the initial part 1 after a dialog receives its molecule."""

        count = len(getattr(self.molecule, "atoms", ()) or ())
        first = self._grrm_part_edit(0) if self.grrm_parts_table.rowCount() else None
        if count and first is not None and not first.text().strip():
            self.grrm_parts_table.setRowCount(0)
            self._add_grrm_part_row(tuple(range(1, count + 1)))
            self._add_grrm_part_row()

    def _assign_selected_atoms_to_grrm_part(self, row: int) -> None:
        selected = self._selected_grrm_atom_numbers()
        if not selected:
            self.grrm_add_interaction_hint.setText("分子ビューで原子を選択してから実行してください。")
            return
        edit = self._grrm_part_edit(row)
        current = self._parse_grrm_indices(edit.text()) if edit is not None else ()
        self._assign_grrm_part_atoms(row, tuple(sorted(set(current) | set(selected))))

    def _normalize_grrm_part_row(self, row: int) -> None:
        edit = self._grrm_part_edit(row)
        if edit is not None:
            self._assign_grrm_part_atoms(row, self._parse_grrm_indices(edit.text()))

    def _assign_grrm_part_atoms(self, row: int, atoms: tuple[int, ...]) -> None:
        count = len(getattr(self.molecule, "atoms", ()) or ())
        assigned = tuple(sorted({atom for atom in atoms if 1 <= atom <= count}))
        for other_row in range(self.grrm_parts_table.rowCount()):
            edit = self._grrm_part_edit(other_row)
            if edit is None:
                continue
            current = set(self._parse_grrm_indices(edit.text()))
            if other_row == row:
                current = set(assigned)
            else:
                current.difference_update(assigned)
            edit.setText(self._format_grrm_atom_numbers(sorted(current)))
        # part 1 is the catch-all group: no atom may remain unassigned.
        allocated = set().union(*(set(self._parse_grrm_indices(self._grrm_part_edit(index).text())) for index in range(self.grrm_parts_table.rowCount()) if self._grrm_part_edit(index) is not None))
        missing = set(range(1, count + 1)) - allocated
        first = self._grrm_part_edit(0)
        if first is not None and missing:
            first_values = set(self._parse_grrm_indices(first.text())) | missing
            first.setText(self._format_grrm_atom_numbers(sorted(first_values)))
        self.grrm_add_interaction_hint.setText("partの重複を除き、全原子をいずれかのpartへ割り当てました。")
        self.update_input_text()

    def _grrm_part_numbers(self) -> tuple[int, ...]:
        values = [0] * len(getattr(self.molecule, "atoms", ()) or ())
        for row in range(self.grrm_parts_table.rowCount()):
            edit = self._grrm_part_edit(row)
            if edit is None:
                continue
            for atom_number in self._parse_grrm_indices(edit.text()):
                if 1 <= atom_number <= len(values):
                    values[atom_number - 1] = row + 1
        return tuple(values)

    def _grrm_fragments(self) -> tuple[tuple[int, ...], ...]:
        fragments: list[tuple[int, ...]] = []
        for row in range(self.grrm_fragments_table.rowCount()):
            cell = self.grrm_fragments_table.cellWidget(row, 1)
            edit = cell.findChild(QtWidgets.QLineEdit) if cell is not None else None
            values = self._parse_grrm_indices(edit.text()) if edit is not None else ()
            if values:
                fragments.append(values)
        return tuple(fragments)

    def _apply_grrm_part_number_to_selection(self) -> None:
        count = len(getattr(self.molecule, "atoms", ()) or ())
        selected = self._selected_grrm_atom_numbers()
        if not count or not selected:
            self.grrm_add_interaction_hint.setText("分子ビューで原子を選択してからpart番号を設定してください。")
            return
        existing = list(self._parse_grrm_indices(self.grrm_part_numbers_edit.text()))
        values = (existing + [0] * count)[:count]
        for atom_number in selected:
            values[atom_number - 1] = self.grrm_part_number_spin.value()
        self.grrm_part_numbers_edit.setText(",".join(str(value) for value in values))
        self.grrm_add_interaction_hint.setText(f"選択原子へpart番号 {self.grrm_part_number_spin.value()} を設定しました。")

    def _add_grrm_add_interaction_row(self, form: QtWidgets.QFormLayout, name: str, label_text: str, widget: QtWidgets.QWidget) -> None:
        label = QtWidgets.QLabel(label_text)
        form.addRow(label, widget)
        self._grrm_add_interaction_rows[name] = (label, widget)

    def _set_grrm_add_interaction_rows(self, visible: set[str]) -> None:
        for name, (label, widget) in self._grrm_add_interaction_rows.items():
            label.setVisible(name in visible)
            widget.setVisible(name in visible)

    def _refresh_grrm_add_interaction_inputs(self, _checked: bool | None = None) -> None:
        job = self.job_combo.currentText().strip().upper()
        required = job == "MC-AFIR" or job.startswith("SC-AFIR")
        if required and not self.grrm_add_interaction_check.isChecked():
            self.grrm_add_interaction_check.blockSignals(True); self.grrm_add_interaction_check.setChecked(True); self.grrm_add_interaction_check.blockSignals(False)
            self._grrm_add_interaction_auto_enabled = True
        elif not required and getattr(self, "_grrm_add_interaction_auto_enabled", False):
            self.grrm_add_interaction_check.blockSignals(True); self.grrm_add_interaction_check.setChecked(False); self.grrm_add_interaction_check.blockSignals(False)
            self._grrm_add_interaction_auto_enabled = False
        self.grrm_add_interaction_check.setEnabled(not required)
        enabled = self.grrm_add_interaction_check.isChecked()
        if job == "MC-AFIR":
            self._set_grrm_add_interaction_rows({"gamma", "parts", "fragments", "pairs"})
            self.grrm_add_interaction_hint.setText("MC-AFIRではAdd Interactionが必須です。part番号、2つのフラグメント、GAMMAを指定します。")
        elif job == "SC-AFIR":
            self._set_grrm_add_interaction_rows({"gamma", "target"})
            self.grrm_add_interaction_hint.setText("SC-AFIRではAdd Interactionが必須です。GAMMAを指定し、必要ならTarget原子を指定します。")
        elif enabled:
            self._set_grrm_add_interaction_rows({"gamma", "fragments", "pairs"})
            self.grrm_add_interaction_hint.setText("任意のAdd Interactionです。Fragments、力ペア、GAMMAを設定します。")
        else:
            self._set_grrm_add_interaction_rows(set())
            self.grrm_add_interaction_hint.setText("このジョブでは任意です。チェックするとAdd Interactionを入力できます。")

    def _add_grrm_required_row(self, form: QtWidgets.QFormLayout, name: str, label_text: str, widget: QtWidgets.QWidget) -> None:
        label = QtWidgets.QLabel(label_text)
        form.addRow(label, widget)
        self._grrm_required_rows[name] = (label, widget)

    def _set_grrm_required_rows(self, visible: set[str], hint: str) -> None:
        for name, (label, widget) in self._grrm_required_rows.items():
            label.setVisible(name in visible)
            widget.setVisible(name in visible)
        self.grrm_required_hint.setText(hint)

    def _refresh_grrm_required_inputs(self, job: str) -> None:
        normalized = job.strip().upper()
        if normalized == "MC-AFIR":
            self._set_grrm_required_rows({"nfault", "nsample"}, "MC-AFIR: NFaultまたはNSampleを指定します。Add Interactionは下の専用枠で必須です。")
        elif normalized == "SC-AFIR":
            self._set_grrm_required_rows(set(), "SC-AFIR: Add Interactionは下の専用枠で必須です。")
        elif normalized == "DS-AFIR":
            self._set_grrm_required_rows({"reactant"}, "DS-AFIR: 初期構造と同じ原子数・元素順のReactant座標が必要です。")
        elif normalized in {"LUP", "REPATH", "RESTRUCT", "REENERGY"}:
            self._set_grrm_required_rows({"infile"}, f"{job}: 前段計算を参照する場合は%infileを指定します。")
        else:
            self._set_grrm_required_rows(set(), f"{job or 'このジョブ'}には、この画面で必須となるGRRM固有入力はありません。必要なオプションは詳細設定から追加できます。")

    def _create_grrm_method_box(self) -> QtWidgets.QGroupBox:
        self.grrm_method_box = QtWidgets.QGroupBox("GRRM17 電子状態計算設定")
        form = QtWidgets.QFormLayout(self.grrm_method_box); form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        self.grrm_method_combo = QtWidgets.QComboBox(); self.grrm_method_combo.setEditable(True); self.grrm_method_combo.addItems(self.GAUSSIAN_METHODS)
        self.grrm_basis_combo = QtWidgets.QComboBox(); self.grrm_basis_combo.setEditable(True); self.grrm_basis_combo.addItems(self.BASIS_SETS)
        form.addRow("計算メソッド", self.grrm_method_combo); form.addRow("基底関数", self.grrm_basis_combo)
        return self.grrm_method_box

    def _create_grrm_advanced_box(self) -> QtWidgets.QGroupBox:
        self.grrm_advanced_box = QtWidgets.QGroupBox("GRRM17 詳細設定")
        form = QtWidgets.QFormLayout(self.grrm_advanced_box); form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        self.grrm_link_edit = QtWidgets.QLineEdit(); self.grrm_link_edit.setPlaceholderText("任意: 外部QMプログラム指定")
        form.addRow("%link", self.grrm_link_edit)
        self.grrm_gaumem_check = QtWidgets.QCheckBox("GauMem"); self.grrm_gaumem_spin = QtWidgets.QSpinBox(); self.grrm_gaumem_spin.setRange(1, 10000000); self.grrm_gaumem_spin.setValue(200); self.grrm_gaumem_spin.setSuffix(" MW")
        self.grrm_gauproc_check = QtWidgets.QCheckBox("GauProc"); self.grrm_gauproc_spin = QtWidgets.QSpinBox(); self.grrm_gauproc_spin.setRange(1, 100000); self.grrm_gauproc_spin.setValue(1)
        for label, check, spin in (("Gaussianメモリ", self.grrm_gaumem_check, self.grrm_gaumem_spin), ("Gaussianプロセス", self.grrm_gauproc_check, self.grrm_gauproc_spin)):
            row = QtWidgets.QHBoxLayout(); row.addWidget(check); row.addWidget(spin); row.addStretch(1); form.addRow(label, row)
        self.grrm_product_edit = QtWidgets.QPlainTextEdit(); self.grrm_product_edit.setMaximumHeight(88); self.grrm_product_edit.setPlaceholderText("SC-AFIR / FREQ用 Product座標: Element x y z")
        self.grrm_external_atoms_edit = QtWidgets.QLineEdit(); self.grrm_external_atoms_edit.setPlaceholderText("例: 1,4,10-12")
        self.grrm_frozen_atoms_edit = QtWidgets.QLineEdit(); self.grrm_frozen_atoms_edit.setPlaceholderText("例: 2,3")
        self.grrm_gauinpb_edit = QtWidgets.QPlainTextEdit(); self.grrm_gauinpb_edit.setMaximumHeight(140); self.grrm_gauinpb_edit.setPlaceholderText("GauInpB～ENDへ入れるGaussian追加入力")
        self.grrm_extra_options_edit = QtWidgets.QPlainTextEdit(); self.grrm_extra_options_edit.setMaximumHeight(70); self.grrm_extra_options_edit.setPlaceholderText("Options末尾へ追加するGRRM17 raw option（1行1項目）")
        form.addRow("Product座標", self.grrm_product_edit); form.addRow("External Atoms", self.grrm_external_atoms_edit); form.addRow("Frozen Atoms", self.grrm_frozen_atoms_edit); form.addRow("GauInpB", self.grrm_gauinpb_edit); form.addRow("追加オプション", self.grrm_extra_options_edit)
        self.grrm_block_template_combo = QtWidgets.QComboBox()
        self.grrm_block_template_combo.addItems(["Add Interaction (2 fragments) … END", "Add Interaction (3 fragments) … END", "Add Interaction (SC-AFIR) … END", "ATOM MASS", "Bond Condition … END", "PriorityPath … END", "ReadMultipleInFile … END"])
        self.grrm_block_template_button = QtWidgets.QPushButton("雛形を追加")
        self.grrm_block_template_button.clicked.connect(self._append_grrm_block_template)
        block_row = QtWidgets.QHBoxLayout(); block_row.addWidget(self.grrm_block_template_combo, 1); block_row.addWidget(self.grrm_block_template_button)
        form.addRow("ブロック構文", block_row)
        for widget in (self.grrm_infile_edit, self.grrm_link_edit, self.grrm_gaumem_check, self.grrm_gaumem_spin, self.grrm_gauproc_check, self.grrm_gauproc_spin, self.grrm_product_edit, self.grrm_reactant_edit, self.grrm_external_atoms_edit, self.grrm_frozen_atoms_edit, self.grrm_gauinpb_edit, self.grrm_extra_options_edit):
            self._connect_grrm_edit_signal(widget)
        return self.grrm_advanced_box

    def _create_grrm_guided_options_box(self) -> QtWidgets.QGroupBox:
        self.grrm_guided_options_box = QtWidgets.QGroupBox("GRRM17 ガイド付きオプション")
        layout = QtWidgets.QVBoxLayout(self.grrm_guided_options_box)
        hint = QtWidgets.QLabel("ジョブに適した探索・最適化・経路・再精密化オプションを追加します。未対応の構文は下の raw option 欄に保持できます。")
        hint.setWordWrap(True); hint.setStyleSheet("color: #666;")
        layout.addWidget(hint)
        add_row = QtWidgets.QHBoxLayout()
        self.grrm_option_keyword_combo = QtWidgets.QComboBox(); self.grrm_option_keyword_combo.setObjectName("grrm_option_keyword")
        self.grrm_option_value_edit = QtWidgets.QLineEdit(); self.grrm_option_value_edit.setObjectName("grrm_option_value")
        self.grrm_option_add_button = QtWidgets.QPushButton("追加")
        add_row.addWidget(self.grrm_option_keyword_combo, 2); add_row.addWidget(self.grrm_option_value_edit, 1); add_row.addWidget(self.grrm_option_add_button)
        layout.addLayout(add_row)
        self.grrm_option_help_label = QtWidgets.QLabel(); self.grrm_option_help_label.setWordWrap(True); self.grrm_option_help_label.setStyleSheet("color: #666;")
        layout.addWidget(self.grrm_option_help_label)
        self.grrm_option_table = QtWidgets.QTableWidget(0, 3)
        self.grrm_option_table.setObjectName("grrm_guided_option_table")
        self.grrm_option_table.setHorizontalHeaderLabels(["カテゴリ", "キーワード", "値"])
        self.grrm_option_table.horizontalHeader().setStretchLastSection(True)
        self.grrm_option_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.grrm_option_remove_button = QtWidgets.QPushButton("選択した項目を削除")
        layout.addWidget(self.grrm_option_table); layout.addWidget(self.grrm_option_remove_button)
        self.grrm_option_add_button.clicked.connect(self._add_grrm_guided_option)
        self.grrm_option_remove_button.clicked.connect(self._remove_grrm_guided_option)
        self.grrm_option_keyword_combo.currentTextChanged.connect(self._on_grrm_option_keyword_changed)
        self.grrm_option_table.itemChanged.connect(self._on_grrm_guided_option_changed)
        for widget in (
            self.grrm_add_interaction_check, self.grrm_gamma_spin, self.grrm_gamma_set_check, self.grrm_gamma_set_spin, self.grrm_target_edit,
            self.grrm_nfault_check,
            self.grrm_nfault_spin, self.grrm_nsample_check, self.grrm_nsample_spin,
            self.grrm_max_path_check, self.grrm_max_path_spin, self.grrm_find_udc_check,
            self.grrm_no_bond_rearrange_check,
        ):
            self._connect_grrm_edit_signal(widget)
        self.grrm_interaction_pairs_edit.textChanged.connect(self._on_grrm_options_edited)
        self.grrm_method_combo.currentTextChanged.connect(self._on_grrm_route_edited)
        self.grrm_basis_combo.currentTextChanged.connect(self._on_grrm_route_edited)
        self._refresh_grrm_option_choices()
        return self.grrm_guided_options_box

    def _refresh_grrm_option_choices(self) -> None:
        if not hasattr(self, "grrm_option_keyword_combo"):
            return
        job = self.job_combo.currentText() if hasattr(self, "job_combo") else "SC-AFIR"
        current = self.grrm_option_keyword_combo.currentData()
        self.grrm_option_keyword_combo.blockSignals(True); self.grrm_option_keyword_combo.clear()
        for spec in grrm17_option_specs_for_job(job):
            self.grrm_option_keyword_combo.addItem(f"[{spec.category}] {spec.keyword}", spec.keyword)
        index = self.grrm_option_keyword_combo.findData(current)
        self.grrm_option_keyword_combo.setCurrentIndex(index if index >= 0 else 0)
        self.grrm_option_keyword_combo.blockSignals(False)
        for row in range(self.grrm_option_table.rowCount() - 1, -1, -1):
            item = self.grrm_option_table.item(row, 1)
            spec = grrm17_option_spec(str(item.data(QtCore.Qt.ItemDataRole.UserRole) if item else ""))
            if spec is not None and not spec.supports(job):
                self.grrm_option_table.removeRow(row)
        self._on_grrm_option_keyword_changed()

    def _on_grrm_option_keyword_changed(self, _text: str = "") -> None:
        spec = grrm17_option_spec(str(self.grrm_option_keyword_combo.currentData() or ""))
        if spec is None:
            self.grrm_option_value_edit.setEnabled(True); self.grrm_option_help_label.setText(""); return
        self.grrm_option_value_edit.setEnabled(spec.value_kind != "flag")
        self.grrm_option_value_edit.setPlaceholderText("不要（ON）" if spec.value_kind == "flag" else ", ".join(spec.choices) if spec.choices else "値")
        self.grrm_option_help_label.setText(spec.description)

    def _add_grrm_guided_option(self) -> None:
        keyword = str(self.grrm_option_keyword_combo.currentData() or "")
        normalized = normalize_grrm17_option(keyword, self.grrm_option_value_edit.text())
        if normalized is None:
            self.grrm_option_help_label.setText("値が不正です。数値または候補値を確認してください。")
            return
        self._append_grrm_guided_option(*normalized)
        self.grrm_option_value_edit.clear()
        self.update_input_text()

    def _append_grrm_guided_option(self, keyword: str, value: str = "") -> None:
        spec = grrm17_option_spec(keyword)
        if spec is None:
            return
        for row in range(self.grrm_option_table.rowCount()):
            item = self.grrm_option_table.item(row, 1)
            if item and item.data(QtCore.Qt.ItemDataRole.UserRole) == spec.keyword:
                self.grrm_option_table.setItem(row, 2, QtWidgets.QTableWidgetItem(value)); return
        row = self.grrm_option_table.rowCount(); self.grrm_option_table.insertRow(row)
        category = QtWidgets.QTableWidgetItem(spec.category); category.setFlags(category.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
        name = QtWidgets.QTableWidgetItem(spec.keyword); name.setData(QtCore.Qt.ItemDataRole.UserRole, spec.keyword); name.setFlags(name.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
        value_item = QtWidgets.QTableWidgetItem(value); value_item.setFlags(value_item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable if spec.value_kind == "flag" else value_item.flags())
        self.grrm_option_table.setItem(row, 0, category); self.grrm_option_table.setItem(row, 1, name); self.grrm_option_table.setItem(row, 2, value_item)

    def _remove_grrm_guided_option(self) -> None:
        rows = sorted({index.row() for index in self.grrm_option_table.selectedIndexes()}, reverse=True)
        for row in rows: self.grrm_option_table.removeRow(row)
        self.update_input_text()

    def _on_grrm_guided_option_changed(self, _item: QtWidgets.QTableWidgetItem) -> None:
        # A loaded input's verbatim Options are exact only until the user edits
        # a structured option.  Thereafter regenerate from the edited model.
        self._grrm_verbatim_options = ()

    def _connect_grrm_edit_signal(self, widget: QtWidgets.QWidget) -> None:
        if isinstance(widget, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)):
            widget.valueChanged.connect(self._on_grrm_options_edited)
        elif isinstance(widget, QtWidgets.QCheckBox):
            widget.toggled.connect(self._on_grrm_options_edited)
        elif isinstance(widget, QtWidgets.QLineEdit):
            widget.textChanged.connect(self._on_grrm_options_edited)
        elif isinstance(widget, QtWidgets.QPlainTextEdit):
            widget.textChanged.connect(self._on_grrm_options_edited)

    def _on_grrm_options_edited(self, *_args) -> None:
        self._grrm_verbatim_options = ()

    def _on_grrm_route_edited(self, *_args) -> None:
        self._grrm_route_text = ""
        self._grrm_verbatim_options = ()

    def _append_grrm_block_template(self) -> None:
        templates = {
            "Add Interaction (2 fragments) … END": "Add Interaction\nFragm.1=1\nFragm.2=2\n1 2\nGAMMA=1000\nEND",
            "Add Interaction (3 fragments) … END": "Add Interaction\nFragm.1=1\nFragm.2=2\nFragm.3=3\n1 2\n1 3\n2 3 -\nGAMMA=1000 set 100\nEND",
            "Add Interaction (SC-AFIR) … END": "Add Interaction\nGAMMA=1000\nEND",
            "ATOM MASS": "ATOM MASS\n1.008",
            "Bond Condition … END": "Bond Condition\n1 2 plus\nEND",
            "PriorityPath … END": "PriorityPath\n1 2 plus\nEND",
            "ReadMultipleInFile … END": "ReadMultipleInFile\nprevious_job\nEND",
        }
        snippet = templates.get(self.grrm_block_template_combo.currentText(), "")
        if not snippet:
            return
        current = self.grrm_extra_options_edit.toPlainText().rstrip()
        self.grrm_extra_options_edit.setPlainText(f"{current}\n{snippet}".strip())

    def _grrm_guided_options(self) -> tuple[tuple[str, str], ...]:
        values: list[tuple[str, str]] = []
        for row in range(self.grrm_option_table.rowCount()):
            name = self.grrm_option_table.item(row, 1); value = self.grrm_option_table.item(row, 2)
            if name is not None:
                values.append((str(name.data(QtCore.Qt.ItemDataRole.UserRole) or ""), value.text() if value else ""))
        return tuple(values)


__all__ = ["Grrm17TabMixin"]
