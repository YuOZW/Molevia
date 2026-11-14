from __future__ import annotations

from typing import Iterable, Optional

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.gaussian.frequencies import table_csv
from molecule_editor.core.gaussian.models import TableData


class ResultsTableWidget(QtWidgets.QTableWidget):
    """Small reusable table widget for calculation-result records."""

    def __init__(self, table: TableData, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self._table = table
        self.setColumnCount(len(table.columns))
        self.setHorizontalHeaderLabels([c.title for c in table.columns])
        self.setRowCount(len(table.rows))
        for r, row in enumerate(table.rows):
            for c, col in enumerate(table.columns):
                value = row.get(col.key, "")
                item = QtWidgets.QTableWidgetItem(_format_cell(value))
                item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                self.setItem(r, c, item)
        self.horizontalHeader().setStretchLastSection(True)
        self.resizeColumnsToContents()
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)

    @property
    def table_data(self) -> TableData:
        return self._table

    def to_csv(self) -> str:
        return table_csv(self._table)


class ResultsTableDialog(QtWidgets.QDialog):
    def __init__(self, tables: Iterable[TableData], parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        from molecule_editor.gui.app_icon import apply_app_icon

        apply_app_icon(self)
        self.setWindowTitle("計算結果テーブル")
        layout = QtWidgets.QVBoxLayout(self)
        self.tabs = QtWidgets.QTabWidget()
        self._widgets: list[ResultsTableWidget] = []
        for table in tables:
            widget = ResultsTableWidget(table, self)
            self._widgets.append(widget)
            self.tabs.addTab(widget, table.title)
        if not self._widgets:
            self.tabs.addTab(QtWidgets.QLabel("表形式の計算結果はありません。"), "データなし")
        layout.addWidget(self.tabs)
        buttons = QtWidgets.QHBoxLayout()
        copy_button = QtWidgets.QPushButton("現在の表をCSVとしてコピー")
        copy_button.clicked.connect(self.copy_current_csv)
        close_button = QtWidgets.QPushButton("閉じる")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(copy_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)
        self.resize(760, 520)

    def copy_current_csv(self) -> None:
        widget = self.tabs.currentWidget()
        if isinstance(widget, ResultsTableWidget):
            QtWidgets.QApplication.clipboard().setText(widget.to_csv())


def _format_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.8g}"
    return str(value)
