from __future__ import annotations

"""Atom property editor dialog and GUI-facing helpers."""

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.property_editors import (
    AtomPropertyEditModel,
    commit_atom_property_model,
    metadata_loss_warnings_for_format,
)
from molecule_editor.core.models import Molecule
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.numeric_controls import disable_wheel


class AtomPropertyDialog(QtWidgets.QDialog):
    """Edit rich per-atom annotations stored in ``Molecule.metadata``.

    The dialog is intentionally thin: validation and commit logic remain in
    :mod:`molecule_editor.core.property_editors` so tests can exercise the same
    chemistry model without opening a modal Qt dialog.
    """

    def __init__(self, molecule: Molecule, atom_index: int, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.molecule = molecule
        self.atom_index = int(atom_index)
        self.setWindowTitle("原子プロパティ")
        apply_app_icon(self)
        self._build_ui()
        self.set_model(AtomPropertyEditModel.from_molecule(molecule, self.atom_index))

    def _spin(self, minimum: int, maximum: int, value: int = 0) -> QtWidgets.QSpinBox:
        spin = QtWidgets.QSpinBox(self)
        spin.setRange(int(minimum), int(maximum))
        spin.setValue(int(value))
        disable_wheel(spin)
        return spin

    def _build_ui(self) -> None:
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        layout.addLayout(form)

        self.element_edit = QtWidgets.QLineEdit(self)
        self.element_edit.setMaxLength(3)
        self.element_edit.setToolTip("元素記号。例: C, N, O, Cl")
        form.addRow("元素", self.element_edit)

        self.formal_charge_spin = self._spin(-8, 8, 0)
        self.formal_charge_spin.setToolTip("形式電荷。例: アンモニウムは +1、カルボキシラート酸素は -1")
        form.addRow("形式電荷", self.formal_charge_spin)

        self.isotope_spin = self._spin(0, 300, 0)
        self.isotope_spin.setSpecialValueText("通常")
        self.isotope_spin.setToolTip("同位体質量数。0 は通常同位体扱いです。")
        form.addRow("同位体", self.isotope_spin)

        self.radical_spin = self._spin(0, 8, 0)
        self.radical_spin.setToolTip("不対電子数。通常は 0 です。")
        form.addRow("ラジカル電子数", self.radical_spin)

        self.aromatic_box = QtWidgets.QCheckBox("芳香族原子", self)
        form.addRow("芳香性", self.aromatic_box)

        self.frozen_box = QtWidgets.QCheckBox("固定原子", self)
        self.frozen_box.setToolTip("Quick Cleanや制約処理で固定対象として扱います。")
        form.addRow("固定", self.frozen_box)

        self.atom_name_edit = QtWidgets.QLineEdit(self)
        form.addRow("原子ラベル", self.atom_name_edit)
        self.residue_name_edit = QtWidgets.QLineEdit(self)
        form.addRow("残基名", self.residue_name_edit)
        self.chain_id_edit = QtWidgets.QLineEdit(self)
        self.chain_id_edit.setMaxLength(4)
        form.addRow("チェーン", self.chain_id_edit)
        self.residue_number_spin = self._spin(-99999, 99999, 0)
        self.residue_number_spin.setSpecialValueText("未指定")
        form.addRow("残基番号", self.residue_number_spin)
        self.mol2_atom_type_edit = QtWidgets.QLineEdit(self)
        form.addRow("MOL2原子タイプ", self.mol2_atom_type_edit)

        self.warning_label = QtWidgets.QLabel("", self)
        self.warning_label.setWordWrap(True)
        self.warning_label.setObjectName("atom_property_warning_label")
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

    def set_model(self, model: AtomPropertyEditModel) -> None:
        self.atom_index = int(model.atom_index)
        self.element_edit.setText(str(model.element or ""))
        self.formal_charge_spin.setValue(int(model.formal_charge))
        self.isotope_spin.setValue(max(0, int(model.isotope)))
        self.radical_spin.setValue(max(0, int(model.radical_electrons)))
        self.aromatic_box.setChecked(bool(model.aromatic))
        self.frozen_box.setChecked(bool(model.frozen))
        self.atom_name_edit.setText(str(model.atom_name or ""))
        self.residue_name_edit.setText(str(model.residue_name or ""))
        self.chain_id_edit.setText(str(model.chain_id or ""))
        self.residue_number_spin.setValue(int(model.residue_number or 0))
        self.mol2_atom_type_edit.setText(str(model.mol2_atom_type or ""))

    def to_model(self) -> AtomPropertyEditModel:
        residue_number = self.residue_number_spin.value()
        return AtomPropertyEditModel(
            atom_index=self.atom_index,
            element=str(self.element_edit.text()).strip(),
            formal_charge=int(self.formal_charge_spin.value()),
            radical_electrons=int(self.radical_spin.value()),
            isotope=int(self.isotope_spin.value()),
            aromatic=bool(self.aromatic_box.isChecked()),
            atom_name=str(self.atom_name_edit.text()).strip(),
            residue_name=str(self.residue_name_edit.text()).strip(),
            chain_id=str(self.chain_id_edit.text()).strip(),
            residue_number=None if residue_number == 0 else int(residue_number),
            frozen=bool(self.frozen_box.isChecked()),
            mol2_atom_type=str(self.mol2_atom_type_edit.text()).strip(),
        )

    def _accept_if_valid(self) -> None:
        warnings = self.to_model().validate()
        blocking = [w for w in warnings if "空" in w or "0以上" in w]
        if blocking:
            self.warning_label.setText("\n".join(blocking))
            return
        self.accept()

    def commit_to_molecule(self, molecule: Molecule | None = None) -> tuple[str, ...]:
        return commit_atom_property_model(molecule or self.molecule, self.to_model())


__all__ = [
    "AtomPropertyDialog",
    "AtomPropertyEditModel",
    "commit_atom_property_model",
    "metadata_loss_warnings_for_format",
]
