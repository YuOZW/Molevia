from __future__ import annotations

from PySide6 import QtCore, QtWidgets


class PreferencesPage(QtWidgets.QWidget):
    changed = QtCore.Signal()
    page_id = ""
    title = ""
    keywords: tuple[str, ...] = ()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.form = QtWidgets.QFormLayout(self)
        self.form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._reset_button = QtWidgets.QPushButton("このページを既定値に戻す")
        self._reset_button.clicked.connect(self.reset_to_defaults)
        self.form.addRow("", self._reset_button)

    def _watch(self, widget) -> None:
        for signal_name in ("currentIndexChanged", "valueChanged", "textChanged", "toggled", "keySequenceChanged"):
            signal = getattr(widget, signal_name, None)
            if signal is not None:
                signal.connect(self._on_widget_changed)
                return

    def _on_widget_changed(self, *_args) -> None:
        """Bridge value-bearing Qt widget signals to the zero-argument page signal."""

        self.changed.emit()

    def search_text(self) -> str:
        labels = [self.title, *self.keywords]
        for row in range(self.form.rowCount()):
            item = self.form.itemAt(row, QtWidgets.QFormLayout.ItemRole.LabelRole)
            if item and item.widget():
                labels.append(item.widget().text())
        return " ".join(labels).lower()

    def reset_to_defaults(self) -> None:  # pragma: no cover - abstract Qt surface
        raise NotImplementedError
