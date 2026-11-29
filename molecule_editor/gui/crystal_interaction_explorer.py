from __future__ import annotations

from typing import Any, Sequence

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.contact_filters import ContactFilterOptions, filter_interactions
from molecule_editor.crystal.interaction_explorer import build_crystal_contact_table_rows, contact_rows_to_highlight_plan, contact_table_rows_to_csv


class CrystalInteractionExplorerDialog(QtWidgets.QDialog):
    """Small Mercury-like interaction table with lightweight filters.

    The dialog is intentionally self-contained.  It reports selected atom ids to
    an optional callback so MainWindow can highlight the corresponding atoms
    without introducing new dependencies into the core analysis layer.
    """

    interactionActivated = QtCore.Signal(list)
    contactHighlighted = QtCore.Signal(object)

    def __init__(self, mol: Molecule, interactions: Sequence[dict[str, Any]], parent=None):
        super().__init__(parent)
        self.setWindowTitle("相互作用エクスプローラ")
        self.resize(980, 620)
        self.mol = mol
        self._all = [dict(item) for item in interactions]
        self._filtered: list[dict[str, Any]] = []
        self._rows = []
        self._build_ui()
        self._apply_filter()

    def _build_ui(self) -> None:
        layout = QtWidgets.QVBoxLayout(self)
        filters = QtWidgets.QGridLayout()
        self.type_edit = QtWidgets.QLineEdit(self)
        self.type_edit.setPlaceholderText("hbond, short_contact, halogen_bond, pi_pi, ch_pi, custom_contact")
        self.element_edit = QtWidgets.QLineEdit(self)
        self.element_edit.setPlaceholderText("例: O,N,Cl。空欄なら全元素")
        self.text_edit = QtWidgets.QLineEdit(self)
        self.text_edit.setPlaceholderText("label検索")
        self.min_distance = QtWidgets.QDoubleSpinBox(self)
        self.max_distance = QtWidgets.QDoubleSpinBox(self)
        for spin in (self.min_distance, self.max_distance):
            spin.setRange(0.0, 20.0)
            spin.setDecimals(3)
            spin.setSingleStep(0.1)
        self.max_distance.setValue(8.0)
        self.intermolecular_combo = QtWidgets.QComboBox(self)
        self.intermolecular_combo.addItem("全て", None)
        self.intermolecular_combo.addItem("分子間のみ", True)
        self.intermolecular_combo.addItem("分子内のみ", False)
        filters.addWidget(QtWidgets.QLabel("種類"), 0, 0)
        filters.addWidget(self.type_edit, 0, 1)
        filters.addWidget(QtWidgets.QLabel("元素"), 0, 2)
        filters.addWidget(self.element_edit, 0, 3)
        filters.addWidget(QtWidgets.QLabel("距離 / Å"), 1, 0)
        filters.addWidget(self.min_distance, 1, 1)
        filters.addWidget(self.max_distance, 1, 2)
        filters.addWidget(self.intermolecular_combo, 1, 3)
        filters.addWidget(QtWidgets.QLabel("検索"), 2, 0)
        filters.addWidget(self.text_edit, 2, 1, 1, 3)
        layout.addLayout(filters)
        button_row = QtWidgets.QHBoxLayout()
        self.apply_button = QtWidgets.QPushButton("絞り込み", self)
        self.copy_button = QtWidgets.QPushButton("CSVをコピー", self)
        button_row.addWidget(self.apply_button)
        button_row.addWidget(self.copy_button)
        button_row.addStretch(1)
        self.summary_label = QtWidgets.QLabel(self)
        button_row.addWidget(self.summary_label)
        layout.addLayout(button_row)
        self.table = QtWidgets.QTableWidget(self)
        self.table.setColumnCount(10)
        self.table.setHorizontalHeaderLabels(["#", "種類", "ラベル", "距離", "角度", "分子間", "原子", "対称操作", "出所", "状態"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close, parent=self)
        layout.addWidget(buttons)
        buttons.rejected.connect(self.reject)
        self.apply_button.clicked.connect(self._apply_filter)
        self.copy_button.clicked.connect(self._copy_csv)
        self.table.itemSelectionChanged.connect(self._emit_selection)
        self.table.itemDoubleClicked.connect(lambda _item: self._emit_selection())

    def _options(self) -> ContactFilterOptions:
        inter = self.intermolecular_combo.currentData()
        return ContactFilterOptions.from_strings(
            types=self.type_edit.text(),
            elements=self.element_edit.text(),
            min_distance=float(self.min_distance.value()),
            max_distance=float(self.max_distance.value()),
            require_intermolecular=inter,
            text=self.text_edit.text().strip(),
        )

    def _apply_filter(self) -> None:
        self._filtered = filter_interactions(self._all, self._options(), self.mol)
        self._rows = build_crystal_contact_table_rows(self.mol, self._filtered)
        self.table.setRowCount(len(self._rows))
        for row, item in enumerate(self._rows):
            values = [
                str(row + 1),
                item.display_type,
                item.label,
                _fmt(item.distance),
                _fmt(item.angle),
                "yes" if item.intermolecular else "",
                item.atom_text,
                item.symmetry_code,
                item.source,
                item.status,
            ]
            for col, value in enumerate(values):
                cell = QtWidgets.QTableWidgetItem(value)
                cell.setToolTip(f"CIF報告値 {item.raw.get('reported_values', {})}\n座標再計算値 {item.raw.get('recalculated_values', {})}")
                self.table.setItem(row, col, cell)
        unresolved = self.mol.metadata.get("crystal_unresolved_reported_contacts") or []
        self.summary_label.setText(f"{len(self._filtered)} / {len(self._all)} contacts / 未解決CIF報告 {len(unresolved)}")
        self.summary_label.setToolTip("\n".join(f"{item.get('label', '')} — {item.get('reason', '')}" for item in unresolved))
        self.table.resizeColumnsToContents()

    def _copy_csv(self) -> None:
        QtGui.QGuiApplication.clipboard().setText(contact_table_rows_to_csv(self._rows))

    def _emit_selection(self) -> None:
        rows = sorted({idx.row() for idx in self.table.selectionModel().selectedRows()})
        plan = contact_rows_to_highlight_plan(self.mol, self._rows, rows)
        atoms = list(plan.selected_atom_indices)
        if atoms:
            self.contactHighlighted.emit(plan)
            self.interactionActivated.emit(atoms)


def _fmt(value: Any) -> str:
    try:
        if value is None:
            return ""
        return f"{float(value):.3f}"
    except Exception:
        return ""
