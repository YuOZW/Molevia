from __future__ import annotations

"""リモート投入プレビュー dialog."""

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.remote_submit_preview import RemoteSubmitPreview
from molecule_editor.gui.app_icon import apply_app_icon


class RemoteSubmitPreviewDialog(QtWidgets.QDialog):
    scriptAccepted = QtCore.Signal(str)

    def __init__(self, preview: RemoteSubmitPreview, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.preview = preview
        self.setWindowTitle("リモート投入プレビュー")
        self.resize(900, 700)

        outer = QtWidgets.QVBoxLayout(self)
        self.tabs = QtWidgets.QTabWidget()
        outer.addWidget(self.tabs, 1)

        self.summary_edit = QtWidgets.QPlainTextEdit(preview.summary_text())
        self.summary_edit.setReadOnly(True)
        self.tabs.addTab(self.summary_edit, "概要")

        self.input_edit = QtWidgets.QPlainTextEdit(preview.input_text)
        self.input_edit.setReadOnly(True)
        self.tabs.addTab(self.input_edit, "入力ファイル")

        self.script_edit = QtWidgets.QPlainTextEdit(preview.script_for_submission)
        self.tabs.addTab(self.script_edit, "投入スクリプト")

        self.extra_edit = QtWidgets.QPlainTextEdit(preview.to_display_sections().get("extra_files", ""))
        self.extra_edit.setReadOnly(True)
        self.tabs.addTab(self.extra_edit, "追加ファイル")

        self.warning_label = QtWidgets.QLabel()
        self.warning_label.setWordWrap(True)
        if preview.validation_issues:
            self.warning_label.setText("投入前に確認してください:\n" + "\n".join("- " + item for item in preview.validation_issues))
        else:
            self.warning_label.setText("プレビューの準備ができました。スクリプトの編集内容は今回の投入にだけ使用されます。")
        outer.addWidget(self.warning_label)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

    def accepted_script_text(self) -> str:
        return self.script_edit.toPlainText()

    def accept(self) -> None:  # noqa: D401 - Qt override
        self.scriptAccepted.emit(self.accepted_script_text())
        super().accept()


__all__ = ["RemoteSubmitPreviewDialog"]
