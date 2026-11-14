from __future__ import annotations

"""Workflow-aware bottom panel for tables, previews, and analysis summaries.

This panel is intentionally lightweight.  It does not replace the dedicated
calculation/crystal dialogs; instead it exposes the most relevant tabular
context for the active workflow and keeps that context synchronized with the
selected molecule and current 3D selection.
"""

from typing import Any, Mapping, Optional, Sequence

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.models import Molecule
from molecule_editor.gui.lazy_numeric_helpers import angle_deg, dihedral_deg, distance
from molecule_editor.workflow import WorkflowState


def _format_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.10g}"
    if isinstance(value, (list, tuple)):
        return ", ".join(_format_value(v) for v in value)
    if isinstance(value, Mapping):
        return "; ".join(f"{k}={_format_value(v)}" for k, v in value.items())
    return str(value)


def _mapping_text(data: Any, *, empty: str) -> str:
    if isinstance(data, Mapping) and data:
        return "\n".join(f"{key}: {_format_value(value)}" for key, value in data.items())
    if isinstance(data, Sequence) and not isinstance(data, (str, bytes, bytearray)):
        lines = []
        for i, value in enumerate(data, start=1):
            if isinstance(value, Mapping):
                lines.append(f"{i}. " + "; ".join(f"{k}={_format_value(v)}" for k, v in value.items()))
            else:
                lines.append(f"{i}. {_format_value(value)}")
        return "\n".join(lines) if lines else empty
    if data not in (None, ""):
        return _format_value(data)
    return empty


class WorkflowBottomPanel(QtWidgets.QGroupBox):
    """Bottom area that switches content by :class:`WorkflowState`."""

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__("ワークフロー情報", parent)
        self.setObjectName("workflow_bottom_panel")
        self.setMinimumHeight(160)
        self.setMaximumHeight(280)
        self.active_workflow_state = WorkflowState.EMPTY

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSpacing(4)

        self.header_label = QtWidgets.QLabel("ワークフロー: 空")
        self.header_label.setObjectName("workflow_bottom_header_label")
        font = self.header_label.font()
        font.setBold(True)
        self.header_label.setFont(font)
        outer.addWidget(self.header_label)

        self.stack = QtWidgets.QStackedWidget()
        self.stack.setObjectName("workflow_bottom_stack")
        outer.addWidget(self.stack, 1)

        self.empty_page = self._create_empty_page()
        self.builder_page = self._create_builder_page()
        self.input_setup_page = self._create_input_setup_page()
        self.result_viewer_page = self._create_result_viewer_page()
        self.crystal_viewer_page = self._create_crystal_viewer_page()
        self.trajectory_viewer_page = self._create_trajectory_viewer_page()

        self._pages: dict[WorkflowState, QtWidgets.QWidget] = {
            WorkflowState.EMPTY: self.empty_page,
            WorkflowState.BUILDER: self.builder_page,
            WorkflowState.INPUT_SETUP: self.input_setup_page,
            WorkflowState.RESULT_VIEWER: self.result_viewer_page,
            WorkflowState.CRYSTAL_VIEWER: self.crystal_viewer_page,
            WorkflowState.TRAJECTORY_VIEWER: self.trajectory_viewer_page,
        }
        for page in self._pages.values():
            self.stack.addWidget(page)

    def current_page(self) -> QtWidgets.QWidget:
        widget = self.stack.currentWidget()
        if widget is None:
            return self.empty_page
        return widget

    def update_for_context(
        self,
        *,
        state: WorkflowState,
        mol: Optional[Molecule],
        selected_atoms: Sequence[int] = (),
        all_molecules: Sequence[Molecule] = (),
    ) -> None:
        self.active_workflow_state = state
        self.header_label.setText(f"Workflow: {state.value}")
        self.header_label.setProperty("workflow_state", state.value)
        self.stack.setCurrentWidget(self._pages.get(state, self.empty_page))
        if state is WorkflowState.BUILDER:
            self._update_builder_page(mol, selected_atoms)
        elif state is WorkflowState.INPUT_SETUP:
            self._update_input_setup_page(mol)
        elif state is WorkflowState.RESULT_VIEWER:
            self._update_result_viewer_page(mol)
        elif state is WorkflowState.CRYSTAL_VIEWER:
            self._update_crystal_viewer_page(mol)
        elif state is WorkflowState.TRAJECTORY_VIEWER:
            self._update_trajectory_viewer_page(mol, all_molecules)
        else:
            self.empty_label.setText("アクティブなワークフローはありません。")

    # ------------------------------------------------------------------
    # Page creation helpers
    # ------------------------------------------------------------------
    def _create_empty_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        page.setObjectName("workflow_bottom_page_empty")
        layout = QtWidgets.QVBoxLayout(page)
        self.empty_label = QtWidgets.QLabel("アクティブなワークフローはありません。")
        self.empty_label.setWordWrap(True)
        layout.addWidget(self.empty_label)
        layout.addStretch(1)
        return page

    def _create_builder_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        page.setObjectName("workflow_bottom_page_builder")
        layout = QtWidgets.QVBoxLayout(page)
        self.builder_selection_label = QtWidgets.QLabel("原子は選択されていません")
        self.builder_selection_label.setObjectName("builder_selection_info_label")
        self.builder_selection_label.setWordWrap(True)
        layout.addWidget(self.builder_selection_label)
        self.builder_measurement_label = QtWidgets.QLabel("距離/角度/二面角: 選択原子を 2〜4 個指定してください。")
        self.builder_measurement_label.setObjectName("builder_measurement_label")
        self.builder_measurement_label.setWordWrap(True)
        layout.addWidget(self.builder_measurement_label)
        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        self.builder_atom_table = self._table("builder_atom_table")
        self.builder_bond_table = self._table("builder_bond_table")
        splitter.addWidget(self.builder_atom_table)
        splitter.addWidget(self.builder_bond_table)
        splitter.setSizes([320, 320])
        layout.addWidget(splitter, 1)
        return page

    def _create_input_setup_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        page.setObjectName("workflow_bottom_page_input_setup")
        layout = QtWidgets.QHBoxLayout(page)
        self.input_route_preview = self._plain("input_route_preview", max_height=92)
        self.input_preview_text = self._plain("input_preview_text", max_height=92)
        self.input_validation_messages = self._plain("input_validation_messages", max_height=92)
        layout.addWidget(self._labeled_widget("Route preview", self.input_route_preview), 1)
        layout.addWidget(self._labeled_widget("Input preview", self.input_preview_text), 2)
        layout.addWidget(self._labeled_widget("検証結果", self.input_validation_messages), 1)
        return page

    def _create_result_viewer_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        page.setObjectName("workflow_bottom_page_result_viewer")
        layout = QtWidgets.QHBoxLayout(page)
        self.result_summary_text = self._plain("result_summary_text")
        self.result_energy_table = self._table("result_energy_table")
        self.result_frequency_table = self._table("result_frequency_table")
        self.result_mo_table = self._table("result_mo_table")
        layout.addWidget(self._labeled_widget("Result summary", self.result_summary_text), 2)
        layout.addWidget(self._labeled_widget("Energy", self.result_energy_table), 1)
        layout.addWidget(self._labeled_widget("Frequency", self.result_frequency_table), 1)
        layout.addWidget(self._labeled_widget("MO", self.result_mo_table), 1)
        return page

    def _create_crystal_viewer_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        page.setObjectName("workflow_bottom_page_crystal_viewer")
        layout = QtWidgets.QHBoxLayout(page)
        self.crystal_contact_summary = self._plain("crystal_contact_summary")
        self.crystal_symmetry_summary = self._plain("crystal_symmetry_summary")
        self.crystal_packing_summary = self._plain("crystal_packing_summary")
        layout.addWidget(self._labeled_widget("Contact summary", self.crystal_contact_summary), 1)
        layout.addWidget(self._labeled_widget("Symmetry summary", self.crystal_symmetry_summary), 1)
        layout.addWidget(self._labeled_widget("Packing summary", self.crystal_packing_summary), 1)
        return page

    def _create_trajectory_viewer_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        page.setObjectName("workflow_bottom_page_trajectory_viewer")
        layout = QtWidgets.QVBoxLayout(page)
        controls = QtWidgets.QHBoxLayout()
        self.trajectory_play_button = QtWidgets.QPushButton("再生")
        self.trajectory_play_button.setObjectName("trajectory_play_button")
        self.trajectory_play_button.setEnabled(False)
        controls.addWidget(self.trajectory_play_button)
        self.trajectory_frame_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.trajectory_frame_slider.setObjectName("trajectory_frame_slider")
        controls.addWidget(self.trajectory_frame_slider, 1)
        self.trajectory_frame_label = QtWidgets.QLabel("フレーム 0/0")
        self.trajectory_frame_label.setObjectName("trajectory_frame_label")
        controls.addWidget(self.trajectory_frame_label)
        layout.addLayout(controls)
        self.trajectory_frame_table = self._table("trajectory_frame_table")
        layout.addWidget(self.trajectory_frame_table, 1)
        return page

    def _plain(self, object_name: str, *, max_height: int | None = None) -> QtWidgets.QPlainTextEdit:
        edit = QtWidgets.QPlainTextEdit()
        edit.setObjectName(object_name)
        edit.setReadOnly(True)
        edit.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        if max_height is not None:
            edit.setMaximumHeight(max_height)
        font = edit.font()
        font.setFamily("Cascadia Mono")
        font.setStyleHint(QtGui.QFont.StyleHint.Monospace)
        edit.setFont(font)
        return edit

    def _table(self, object_name: str) -> QtWidgets.QTableWidget:
        table = QtWidgets.QTableWidget()
        table.setObjectName(object_name)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        return table

    def _labeled_widget(self, label: str, widget: QtWidgets.QWidget) -> QtWidgets.QWidget:
        box = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        caption = QtWidgets.QLabel(label)
        caption.setProperty("workflow_bottom_caption", True)
        layout.addWidget(caption)
        layout.addWidget(widget, 1)
        return box

    # ------------------------------------------------------------------
    # Page update helpers
    # ------------------------------------------------------------------
    def _update_builder_page(self, mol: Optional[Molecule], selected_atoms: Sequence[int]) -> None:
        if mol is None:
            self.builder_selection_label.setText("分子が読み込まれていません")
            self.builder_measurement_label.setText("距離/角度/二面角: -")
            self._set_table_rows(self.builder_atom_table, [], ["index", "element", "x", "y", "z"])
            self._set_table_rows(self.builder_bond_table, [], ["i", "j", "order"])
            return
        selected = [int(i) for i in selected_atoms if 0 <= int(i) < len(mol.atoms)]
        if not selected:
            self.builder_selection_label.setText("原子は選択されていません")
        else:
            self.builder_selection_label.setText("選択原子: " + "  →  ".join(f"{i + 1}:{mol.atoms[i].symbol}" for i in selected))
        measurement = "距離/角度/二面角: 選択原子を 2〜4 個指定してください。"
        try:
            if len(selected) >= 4:
                i, j, k, l = selected[-4], selected[-3], selected[-2], selected[-1]
                measurement = f"Dihedral Atom {i + 1}-{j + 1}-{k + 1}-{l + 1}: {dihedral_deg(mol.atoms[i], mol.atoms[j], mol.atoms[k], mol.atoms[l]):.4f}°"
            elif len(selected) == 3:
                i, j, k = selected[-3], selected[-2], selected[-1]
                measurement = f"Angle Atom {i + 1}-{j + 1}-{k + 1}: {angle_deg(mol.atoms[i], mol.atoms[j], mol.atoms[k]):.4f}°"
            elif len(selected) == 2:
                i, j = selected[-2], selected[-1]
                measurement = f"Distance Atom {i + 1}-{j + 1}: {distance(mol.atoms[i], mol.atoms[j]):.6f} Å"
        except Exception as exc:
            measurement = f"測定値を計算できません: {exc}"
        self.builder_measurement_label.setText(measurement)
        atom_rows = [
            {"index": i + 1, "element": mol.atoms[i].symbol, "x": mol.atoms[i].x, "y": mol.atoms[i].y, "z": mol.atoms[i].z}
            for i in selected
        ]
        self._set_table_rows(self.builder_atom_table, atom_rows, ["index", "element", "x", "y", "z"])
        selected_set = set(selected)
        bond_rows = []
        for bond in mol.bonds:
            if bond.i in selected_set and bond.j in selected_set:
                bond_rows.append({"i": bond.i + 1, "j": bond.j + 1, "order": bond.order})
        self._set_table_rows(self.builder_bond_table, bond_rows, ["i", "j", "order"])

    def _update_input_setup_page(self, mol: Optional[Molecule]) -> None:
        md = mol.metadata if mol is not None else {}
        route = md.get("gaussian_route") or md.get("route") or md.get("route_preview") or "Route preview はまだありません。"
        preview = md.get("gaussian_input_text") or md.get("input_text") or md.get("input_preview") or getattr(mol, "comment", "") if mol is not None else ""
        if not str(preview).strip():
            preview = "Input preview はまだありません。"
        messages = md.get("validation_messages") or md.get("input_validation_messages") or md.get("validation_summary") or "検証メッセージはまだありません。"
        self.input_route_preview.setPlainText(_mapping_text(route, empty="Route preview はまだありません。"))
        self.input_preview_text.setPlainText(_mapping_text(preview, empty="Input preview はまだありません。"))
        self.input_validation_messages.setPlainText(_mapping_text(messages, empty="検証メッセージはまだありません。"))

    def _update_result_viewer_page(self, mol: Optional[Molecule]) -> None:
        if mol is None:
            self.result_summary_text.setPlainText("計算結果が選択されていません。")
            self._set_table_rows(self.result_energy_table, [], ["step", "energy_hartree", "label"])
            self._set_table_rows(self.result_frequency_table, [], ["index", "frequency_cm-1"])
            self._set_table_rows(self.result_mo_table, [], ["index", "energy", "occupation"])
            return
        try:
            from molecule_editor.gui.result_dashboard import result_dashboard_model_from_molecule

            model = result_dashboard_model_from_molecule(mol)
            self.result_summary_text.setPlainText(model.summary_text())
            energy = model.section("Energy timeline")
            freqs = model.section("Frequencies")
            mo = model.section("Molecular orbitals") or model.section("MO")
            self._set_table_rows(self.result_energy_table, list(energy.rows) if energy else [], ["step", "energy_hartree", "label"])
            self._set_table_rows(self.result_frequency_table, list(freqs.rows) if freqs else [], ["index", "frequency_cm-1", "intensity"])
            self._set_table_rows(self.result_mo_table, list(mo.rows) if mo else [], ["index", "energy", "occupation", "symmetry"])
        except Exception as exc:
            self.result_summary_text.setPlainText(f"Result summary を生成できません: {exc}")
            self._set_table_rows(self.result_energy_table, [], ["step", "energy_hartree", "label"])
            self._set_table_rows(self.result_frequency_table, [], ["index", "frequency_cm-1"])
            self._set_table_rows(self.result_mo_table, [], ["index", "energy", "occupation"])

    def _update_crystal_viewer_page(self, mol: Optional[Molecule]) -> None:
        md = mol.metadata if mol is not None else {}
        contacts = md.get("crystal_contacts") or md.get("crystal_last_interactions") or md.get("crystal_custom_contacts")
        symmetry = md.get("crystal_summary") or md.get("symmetry_summary") or md.get("crystal_symmetry_operations")
        packing = md.get("crystal_packing_summary") or md.get("packing_summary") or md.get("crystal_instances")
        self.crystal_contact_summary.setPlainText(_mapping_text(contacts, empty="Contact summary はまだありません。"))
        self.crystal_symmetry_summary.setPlainText(_mapping_text(symmetry, empty="Symmetry summary はまだありません。"))
        self.crystal_packing_summary.setPlainText(_mapping_text(packing, empty="Packing summary はまだありません。"))

    def _update_trajectory_viewer_page(self, mol: Optional[Molecule], all_molecules: Sequence[Molecule]) -> None:
        rows: list[dict[str, Any]] = []
        frame_count = 0
        current = 1
        if mol is not None:
            md = mol.metadata or {}
            for key in ("frame_count", "trajectory_frame_count", "multi_structure_count"):
                try:
                    frame_count = max(frame_count, int(md.get(key, 0) or 0))
                except Exception:
                    pass
            try:
                current = int(md.get("frame_index") or md.get("trajectory_frame_index") or 1)
            except Exception:
                current = 1
            try:
                from molecule_editor.gui.trajectory_viewer import trajectory_frames_for_molecule

                records = trajectory_frames_for_molecule(all_molecules, mol)
            except Exception:
                records = ()
            if records:
                frame_count = max(frame_count, max(rec.index for rec in records))
                rows = [
                    {"frame": rec.index, "label": rec.label, "energy_hartree": rec.energy, "time_ps": rec.time_ps, "timestep": rec.timestep}
                    for rec in records
                ]
            elif frame_count > 0:
                rows = [{"frame": i, "label": f"Frame {i}"} for i in range(1, frame_count + 1)]
        if frame_count <= 0:
            frame_count = max(1, len(rows))
        current = max(1, min(current, frame_count))
        blocker = QtCore.QSignalBlocker(self.trajectory_frame_slider)
        try:
            self.trajectory_frame_slider.setRange(1, max(1, frame_count))
            self.trajectory_frame_slider.setValue(current)
            self.trajectory_frame_slider.setEnabled(frame_count > 1)
        finally:
            del blocker
        self.trajectory_frame_label.setText(f"Frame {current}/{frame_count}")
        self._set_table_rows(self.trajectory_frame_table, rows, ["frame", "label", "energy_hartree", "time_ps", "timestep"])

    def _set_table_rows(self, table: QtWidgets.QTableWidget, rows: Sequence[Mapping[str, Any]], columns: Sequence[str]) -> None:
        ordered_columns = list(columns)
        for row in rows:
            for key in row.keys():
                if str(key) not in ordered_columns:
                    ordered_columns.append(str(key))
        table.setColumnCount(len(ordered_columns))
        table.setHorizontalHeaderLabels(ordered_columns)
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, key in enumerate(ordered_columns):
                item = QtWidgets.QTableWidgetItem(_format_value(row.get(key, "")))
                table.setItem(r, c, item)
        table.resizeColumnsToContents()
