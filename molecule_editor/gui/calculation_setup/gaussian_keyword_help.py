from __future__ import annotations

from PySide6 import QtWidgets

from molecule_editor.core.gaussian_keyword_dictionary import gaussian_keyword_dictionary, keyword_tooltip_text
from molecule_editor.gui.app_icon import apply_app_icon


class GaussianKeywordHelpDialog(QtWidgets.QDialog):
    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.setWindowTitle("Gaussianキーワード辞書")
        self.resize(760, 540)
        outer = QtWidgets.QVBoxLayout(self)
        self.search_edit = QtWidgets.QLineEdit()
        self.search_edit.setPlaceholderText("keyword検索")
        outer.addWidget(self.search_edit)
        self.text_edit = QtWidgets.QPlainTextEdit()
        self.text_edit.setReadOnly(True)
        outer.addWidget(self.text_edit, 1)
        self.search_edit.textChanged.connect(self._refresh)
        self._refresh()

    def _refresh(self) -> None:
        needle = self.search_edit.text().strip().lower()
        lines = []
        for entry in gaussian_keyword_dictionary().values():
            text = keyword_tooltip_text(entry.token)
            if needle and needle not in text.lower() and needle not in entry.token.lower():
                continue
            lines.append(text)
            lines.append("-" * 40)
        self.text_edit.setPlainText("\n".join(lines).rstrip())


__all__ = ["GaussianKeywordHelpDialog"]
