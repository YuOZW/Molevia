from __future__ import annotations

from typing import Iterable, Optional

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.property_tables import TableData, table_atom_index_for_row, table_csv, table_orbital_index_for_row


class PropertyTableWidget(QtWidgets.QTableWidget):
    """Result-property table with row-selection signals for 3D synchronization."""

    atomSelected = QtCore.Signal(int)
    orbitalSelected = QtCore.Signal(int)

    def __init__(self, table: TableData, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self._table = table
        self.setObjectName(_object_name_for_table(table))
        self.setColumnCount(len(table.columns))
        self.setHorizontalHeaderLabels([c.title for c in table.columns])
        self.setRowCount(len(table.rows))
        for r, row in enumerate(table.rows):
            for c, col in enumerate(table.columns):
                item = QtWidgets.QTableWidgetItem(_format_cell(row.get(col.key, "")))
                item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                item.setData(QtCore.Qt.ItemDataRole.UserRole, row.get(col.key))
                self.setItem(r, c, item)
        self.horizontalHeader().setStretchLastSection(True)
        self.resizeColumnsToContents()
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.cellClicked.connect(self._emit_current_row_selection)
        self.itemSelectionChanged.connect(self._emit_selected_row_selection)

    @property
    def table_data(self) -> TableData:
        return self._table

    def to_csv(self) -> str:
        return table_csv(self._table)

    def _emit_selected_row_selection(self) -> None:
        ranges = self.selectedRanges()
        if not ranges:
            return
        self._emit_current_row_selection(ranges[0].topRow(), 0)

    def _emit_current_row_selection(self, row: int, _column: int = 0) -> None:
        if any(col.key == "atom_index" for col in self._table.columns):
            atom_index = table_atom_index_for_row(self._table, int(row))
            if atom_index is not None:
                self.atomSelected.emit(int(atom_index))
        if any(col.key == "orbital_index" for col in self._table.columns):
            orbital_index = table_orbital_index_for_row(self._table, int(row))
            if orbital_index is not None:
                self.orbitalSelected.emit(int(orbital_index))


class PropertyTablesDialog(QtWidgets.QDialog):
    atomSelected = QtCore.Signal(int)
    orbitalSelected = QtCore.Signal(int)

    def __init__(self, tables: Iterable[TableData], parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        from molecule_editor.gui.app_icon import apply_app_icon

        apply_app_icon(self)
        self.setWindowTitle("MO／電荷／NMRテーブル")
        self.setObjectName("property_tables_dialog")
        layout = QtWidgets.QVBoxLayout(self)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setObjectName("property_tables_tabs")
        self._widgets: list[PropertyTableWidget] = []
        for table in tables:
            widget = PropertyTableWidget(table, self)
            widget.atomSelected.connect(self.atomSelected)
            widget.orbitalSelected.connect(self.orbitalSelected)
            self._widgets.append(widget)
            self.tabs.addTab(widget, table.title)
        if not self._widgets:
            empty = QtWidgets.QLabel("MO／電荷／NMRのプロパティテーブルはありません。")
            empty.setObjectName("property_tables_empty_label")
            self.tabs.addTab(empty, "データなし")
        layout.addWidget(self.tabs)
        buttons = QtWidgets.QHBoxLayout()
        self.copy_button = QtWidgets.QPushButton("現在の表をCSVとしてコピー")
        self.copy_button.setObjectName("property_table_copy_csv_button")
        self.copy_button.clicked.connect(self.copy_current_csv)
        self.close_button = QtWidgets.QPushButton("閉じる")
        self.close_button.clicked.connect(self.accept)
        buttons.addWidget(self.copy_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)
        self.resize(820, 520)

    def copy_current_csv(self) -> None:
        widget = self.tabs.currentWidget()
        if isinstance(widget, PropertyTableWidget):
            QtWidgets.QApplication.clipboard().setText(widget.to_csv())


def _object_name_for_table(table: TableData) -> str:
    key = table.title.lower().replace(" ", "_").replace("/", "_")
    safe = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in key).strip("_")
    return f"property_table_{safe or 'table'}"


def _format_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.8g}"
    return str(value)
