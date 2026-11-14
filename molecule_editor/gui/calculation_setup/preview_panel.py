from __future__ import annotations

"""Preview-panel helpers shared by current and future calculation setup UIs."""

from dataclasses import dataclass

from PySide6 import QtGui, QtWidgets


@dataclass(frozen=True)
class PreviewDocument:
    title: str
    text: str
    language: str = "text"

    @property
    def is_empty(self) -> bool:
        return not self.text.strip()

    def first_lines(self, count: int = 8) -> str:
        lines = self.text.splitlines()
        return "\n".join(lines[: max(0, int(count))])


def make_preview_document(title: str, text: str, *, language: str = "text") -> PreviewDocument:
    return PreviewDocument(title=title.strip() or "入力プレビュー", text=text or "", language=language)


class CalculationSetupPreviewMixin:
    """Route/input/validation preview widgets for the calculation setup dialog."""

    def _create_input_text_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        self.input_text_edit = QtWidgets.QPlainTextEdit()
        self.input_text_edit.setObjectName("gaussian_input_preview")
        self.input_text_edit.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self.input_text_edit.setPlaceholderText("設定に基づくインプットファイルの内容を表示します。")
        self.input_text_edit.setFont(font)
        layout.addWidget(QtWidgets.QLabel("入力プレビュー"))
        layout.addWidget(self.input_text_edit, 1)

        self.validation_summary_edit = self._preview_edit("gaussian_validation_summary", font, max_height=82)
        self.validation_summary_edit.setPlaceholderText("検証結果の概要")
        layout.addWidget(QtWidgets.QLabel("検証メッセージ"))
        layout.addWidget(self.validation_summary_edit)
        return tab

    def _preview_edit(self, object_name: str, font: QtGui.QFont, *, max_height: int) -> QtWidgets.QPlainTextEdit:
        edit = QtWidgets.QPlainTextEdit()
        edit.setObjectName(object_name)
        edit.setReadOnly(True)
        edit.setMaximumHeight(max_height)
        edit.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        edit.setFont(font)
        return edit

    def update_input_text(self) -> None:
        if not hasattr(self, "input_text_edit"):
            return
        program = self.program_combo.currentText() if hasattr(self, "program_combo") else "Gaussian"
        validation_text = ""
        try:
            if program == "xTB":
                text = self._build_xtb_input_text()
                validation_text = self._build_validation_summary_text()
            elif program == "PSI4":
                text = self._build_psi4_input_text()
                validation_text = self._build_validation_summary_text()
            elif program == "LAMMPS":
                text = self._build_lammps_input_text()
                validation_text = self._build_validation_summary_text()
            elif program == "GRRM17":
                text = self._build_grrm17_input_text()
                validation_text = self._build_validation_summary_text()
            else:
                validation_text = self._build_validation_summary_text()
                text = self._build_gaussian_input_text()
        except Exception as exc:  # keep live preview non-blocking
            text = f"入力プレビューを生成できませんでした:\n{exc}"
            validation_text = validation_text or str(exc)
        self._set_plain_preserving_view(self.input_text_edit, text)
        if hasattr(self, "validation_summary_edit"):
            self.validation_summary_edit.setPlainText(validation_text)

    def _set_plain_preserving_view(self, edit: QtWidgets.QPlainTextEdit, text: str) -> None:
        cursor_position = edit.textCursor().position()
        scroll_value = edit.verticalScrollBar().value()
        edit.blockSignals(True)
        edit.setPlainText(text)
        edit.blockSignals(False)
        cursor = edit.textCursor()
        cursor.setPosition(min(cursor_position, len(text)))
        edit.setTextCursor(cursor)
        edit.verticalScrollBar().setValue(scroll_value)


__all__ = ["PreviewDocument", "make_preview_document", "CalculationSetupPreviewMixin"]
