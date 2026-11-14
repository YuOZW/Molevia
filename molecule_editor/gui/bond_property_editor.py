from __future__ import annotations

"""Bond property editor dialog and GUI-facing helpers."""

from PySide6 import QtWidgets

from molecule_editor.core.models import AROMATIC_BOND_ORDER, Molecule
from molecule_editor.core.property_editors import (
    BondPropertyEditModel,
    commit_bond_property_model,
    metadata_loss_warnings_for_format,
)
from molecule_editor.gui.app_icon import apply_app_icon


class BondPropertyDialog(QtWidgets.QDialog):
    """Edit bond order and rich bond annotations stored in metadata."""

    def __init__(self, molecule: Molecule, bond_index: int, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.molecule = molecule
        self.bond_index = int(bond_index)
        self.setWindowTitle("結合プロパティ")
        apply_app_icon(self)
        self._build_ui()
        self.set_model(BondPropertyEditModel.from_molecule(molecule, self.bond_index))

    def _build_ui(self) -> None:
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        layout.addLayout(form)

        self.endpoint_label = QtWidgets.QLabel("", self)
        form.addRow("原子", self.endpoint_label)

        self.order_combo = QtWidgets.QComboBox(self)
        self.order_combo.addItem("単結合", 1)
        self.order_combo.addItem("二重結合", 2)
        self.order_combo.addItem("三重結合", 3)
        self.order_combo.addItem("芳香族/非局在", AROMATIC_BOND_ORDER)
        self.order_combo.currentIndexChanged.connect(self._sync_aromatic_from_order)
        form.addRow("結合次数", self.order_combo)

        self.aromatic_box = QtWidgets.QCheckBox("芳香族結合", self)
        self.aromatic_box.toggled.connect(self._sync_order_from_aromatic)
        form.addRow("芳香性", self.aromatic_box)

        self.dative_box = QtWidgets.QCheckBox("配位結合", self)
        form.addRow("配位", self.dative_box)

        self.weak_box = QtWidgets.QCheckBox("弱い相互作用／接触", self)
        form.addRow("弱い結合", self.weak_box)

        self.frozen_box = QtWidgets.QCheckBox("固定結合", self)
        form.addRow("固定", self.frozen_box)

        self.order_label_edit = QtWidgets.QLineEdit(self)
        form.addRow("表示ラベル", self.order_label_edit)

        self.warning_label = QtWidgets.QLabel("", self)
        self.warning_label.setWordWrap(True)
        self.warning_label.setObjectName("bond_property_warning_label")
        layout.addWidget(self.warning_label)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("適用")
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("キャンセル")
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _sync_aromatic_from_order(self) -> None:
        aromatic = self.order_combo.currentData() == AROMATIC_BOND_ORDER
        if self.aromatic_box.isChecked() != aromatic:
            self.aromatic_box.blockSignals(True)
            try:
                self.aromatic_box.setChecked(aromatic)
            finally:
                self.aromatic_box.blockSignals(False)

    def _sync_order_from_aromatic(self, checked: bool) -> None:
        if checked:
            idx = self.order_combo.findData(AROMATIC_BOND_ORDER)
            if idx >= 0 and self.order_combo.currentIndex() != idx:
                self.order_combo.blockSignals(True)
                try:
                    self.order_combo.setCurrentIndex(idx)
                finally:
                    self.order_combo.blockSignals(False)

    def set_model(self, model: BondPropertyEditModel) -> None:
        self.bond_index = int(model.bond_index)
        self.endpoint_label.setText(f"{int(model.atom_i) + 1} - {int(model.atom_j) + 1}")
        idx = self.order_combo.findData(AROMATIC_BOND_ORDER if model.aromatic else int(model.order))
        self.order_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.aromatic_box.setChecked(bool(model.aromatic))
        self.dative_box.setChecked(bool(model.dative))
        self.weak_box.setChecked(bool(model.weak))
        self.frozen_box.setChecked(bool(model.frozen))
        self.order_label_edit.setText(str(model.order_label or ""))

    def to_model(self) -> BondPropertyEditModel:
        base = BondPropertyEditModel.from_molecule(self.molecule, self.bond_index)
        base.order = int(self.order_combo.currentData() or 1)
        base.aromatic = bool(self.aromatic_box.isChecked())
        base.dative = bool(self.dative_box.isChecked())
        base.weak = bool(self.weak_box.isChecked())
        base.frozen = bool(self.frozen_box.isChecked())
        base.order_label = str(self.order_label_edit.text()).strip()
        return base

    def _accept_if_valid(self) -> None:
        warnings = self.to_model().validate()
        # Warnings are non-blocking for unusual but representable chemistry.
        self.warning_label.setText("\n".join(warnings))
        self.accept()

    def commit_to_molecule(self, molecule: Molecule | None = None) -> tuple[str, ...]:
        return commit_bond_property_model(molecule or self.molecule, self.to_model())


__all__ = [
    "BondPropertyDialog",
    "BondPropertyEditModel",
    "commit_bond_property_model",
    "metadata_loss_warnings_for_format",
]
