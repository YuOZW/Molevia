from __future__ import annotations

from PySide6 import QtGui, QtWidgets


class JobLogPanel(QtWidgets.QWidget):
    """Small reusable log/tail viewer for remote jobs."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.log_edit = QtWidgets.QPlainTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self.log_edit.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont))
        self.log_edit.setPlaceholderText("リモートの標準出力・標準エラー・ログ末尾をここに表示します。")
        layout.addWidget(self.log_edit)

    def set_log_text(self, text: str) -> None:
        self.log_edit.setPlainText(text or "")
        self.log_edit.moveCursor(QtGui.QTextCursor.MoveOperation.End)

    def append_log_text(self, text: str) -> None:
        if not text:
            return
        self.log_edit.moveCursor(QtGui.QTextCursor.MoveOperation.End)
        self.log_edit.insertPlainText(text)
        self.log_edit.moveCursor(QtGui.QTextCursor.MoveOperation.End)

    def text(self) -> str:
        return self.log_edit.toPlainText()
