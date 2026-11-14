from __future__ import annotations

from collections.abc import Callable

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.diagnostics import DiagnosticBundle, DiagnosticMessage
from molecule_editor.gui.app_icon import apply_app_icon


class DiagnosticDialog(QtWidgets.QDialog):
    def __init__(
        self,
        diagnostic: DiagnosticMessage | DiagnosticBundle,
        parent=None,  # noqa: ANN001
        *,
        open_help_topic: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        if isinstance(diagnostic, DiagnosticMessage):
            bundle = DiagnosticBundle("Molevia 診断情報", (diagnostic,))
        else:
            bundle = diagnostic
        self._bundle = bundle
        self._open_help_topic = open_help_topic
        self.setWindowTitle(bundle.title)
        self.resize(780, 520)
        layout = QtWidgets.QVBoxLayout(self)
        self.summary = QtWidgets.QLabel(self._summary_text(bundle), self)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.detail = QtWidgets.QPlainTextEdit(self)
        self.detail.setReadOnly(True)
        self.detail.setPlainText(bundle.copy_text())
        layout.addWidget(self.detail, 1)
        row = QtWidgets.QHBoxLayout()
        copy_button = QtWidgets.QPushButton("詳細をコピー", self)
        help_button = QtWidgets.QPushButton("関連Help", self)
        close_button = QtWidgets.QPushButton("閉じる", self)
        copy_button.clicked.connect(self.copy_details)
        help_button.clicked.connect(self.open_help_preview)
        close_button.clicked.connect(self.accept)
        help_button.setEnabled(self._open_help_topic is not None)
        row.addWidget(copy_button)
        row.addWidget(help_button)
        row.addStretch(1)
        row.addWidget(close_button)
        layout.addLayout(row)

    def copy_details(self) -> None:
        QtGui.QGuiApplication.clipboard().setText(self._bundle.copy_text())

    def open_help_preview(self) -> None:
        callback = self._open_help_topic
        if callback is None:
            return
        topic = self._bundle.messages[0].help_topic if self._bundle.messages else "quick_start"
        self.accept()
        QtCore.QTimer.singleShot(0, lambda value=str(topic): callback(value))

    @staticmethod
    def _summary_text(bundle: DiagnosticBundle) -> str:
        if not bundle.messages:
            return "診断メッセージはありません。"
        first = bundle.messages[0]
        return f"[{bundle.worst_severity()}] {first.user_message}"
