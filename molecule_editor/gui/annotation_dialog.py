from __future__ import annotations

from PySide6 import QtWidgets

from molecule_editor.core.annotation_model import AnnotationItem, AnnotationLayer, new_atom_label
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.numeric_controls import NoWheelSpinBox


class AnnotationDialog(QtWidgets.QDialog):
    """Small editor for atom-anchored labels/callouts.

    The dialog intentionally edits the GUI-neutral AnnotationLayer; rendering is
    handled by future overlay plumbing.  It is safe to open even when no molecule
    is loaded because it does not mutate molecular coordinates.
    """

    def __init__(self, atom_count: int = 0, layer: AnnotationLayer | None = None, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        apply_app_icon(self)
        self.setWindowTitle("注釈 / callout")
        self._layer = layer or AnnotationLayer()
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.atom_spin = NoWheelSpinBox(self)
        self.atom_spin.setRange(1, max(1, int(atom_count)))
        self.atom_spin.setEnabled(atom_count > 0)
        self.text_edit = QtWidgets.QLineEdit(self)
        self.text_edit.setPlaceholderText("例: H-bond donor, TS vector, residue label")
        form.addRow("原子番号", self.atom_spin)
        form.addRow("ラベル", self.text_edit)
        layout.addLayout(form)
        self.preview = QtWidgets.QPlainTextEdit(self)
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(120)
        layout.addWidget(self.preview)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.text_edit.textChanged.connect(self._update_preview)
        self.atom_spin.valueChanged.connect(self._update_preview)
        self._update_preview()

    def annotation_layer(self) -> AnnotationLayer:
        text = self.text_edit.text().strip()
        if not text or not self.atom_spin.isEnabled():
            return self._layer
        return self._layer.add(new_atom_label(self.atom_spin.value() - 1, text))

    def _update_preview(self) -> None:
        text = self.text_edit.text().strip() or "(empty)"
        atom_label = self.atom_spin.value() if self.atom_spin.isEnabled() else "n/a"
        self.preview.setPlainText(f"Atom {atom_label}: {text}")
