from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.performance import perf_span

from molecule_editor.gui.lazy_numeric_helpers import (
    angle_deg,
    dihedral_deg,
    distance,
    set_angle,
    set_dihedral,
    set_distance,
)
if TYPE_CHECKING:
    from molecule_editor.gui.molecule_view import VTKMoleculeView


class MeasurementPanel(QtWidgets.QGroupBox):
    def __init__(self, view: VTKMoleculeView, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__("選択 / 測長 / 構造変更", parent)
        self.view = view
        layout = QtWidgets.QGridLayout(self)

        self.selection_label = QtWidgets.QLabel("原子は選択されていません")
        self.selection_label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        layout.addWidget(self.selection_label, 0, 0, 1, 4)

        self.distance_spin = QtWidgets.QDoubleSpinBox()
        self.distance_spin.setRange(0.0, 10000.0)
        self.distance_spin.setDecimals(6)
        self.distance_spin.setSuffix(" Å")
        self.distance_spin.setSingleStep(0.01)
        self.distance_apply = QtWidgets.QPushButton("結合長を変更")
        layout.addWidget(QtWidgets.QLabel("2原子:"), 1, 0)
        layout.addWidget(self.distance_spin, 1, 1)
        layout.addWidget(self.distance_apply, 1, 2)

        self.angle_spin = QtWidgets.QDoubleSpinBox()
        self.angle_spin.setRange(0.0, 180.0)
        self.angle_spin.setDecimals(4)
        self.angle_spin.setSuffix(" °")
        self.angle_spin.setSingleStep(1.0)
        self.angle_apply = QtWidgets.QPushButton("結合角を変更")
        layout.addWidget(QtWidgets.QLabel("3原子:"), 2, 0)
        layout.addWidget(self.angle_spin, 2, 1)
        layout.addWidget(self.angle_apply, 2, 2)

        self.dihedral_spin = QtWidgets.QDoubleSpinBox()
        self.dihedral_spin.setRange(-180.0, 180.0)
        self.dihedral_spin.setDecimals(4)
        self.dihedral_spin.setSuffix(" °")
        self.dihedral_spin.setSingleStep(1.0)
        self.dihedral_apply = QtWidgets.QPushButton("二面角を変更")
        layout.addWidget(QtWidgets.QLabel("4原子:"), 3, 0)
        layout.addWidget(self.dihedral_spin, 3, 1)
        layout.addWidget(self.dihedral_apply, 3, 2)

        self.bond_order_combo = QtWidgets.QComboBox()
        self.bond_order_combo.addItems(["単結合", "二重結合", "三重結合", "1.5重結合（芳香族）"])
        self.bond_order_apply = QtWidgets.QPushButton("結合を変更")
        layout.addWidget(QtWidgets.QLabel("最後の2原子:"), 4, 0)
        layout.addWidget(self.bond_order_combo, 4, 1)
        layout.addWidget(self.bond_order_apply, 4, 2)

        self.clear_button = QtWidgets.QPushButton("選択を解除")
        layout.addWidget(self.clear_button, 5, 0, 1, 3)
        layout.setColumnStretch(3, 1)

        self.distance_apply.clicked.connect(self.apply_distance)
        self.angle_apply.clicked.connect(self.apply_angle)
        self.dihedral_apply.clicked.connect(self.apply_dihedral)
        self.bond_order_apply.clicked.connect(self.apply_bond_order)
        self.clear_button.clicked.connect(self.view.clear_selection)
        self.view.selection_changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        selection_count = len(getattr(self.view, "selected_atoms", []) or [])
        reason = str(getattr(self.view, "_selection_changed_reason", "") or "selection")
        with perf_span("gui.selection.measurement_panel.refresh", selection_count=selection_count, reason=reason):
            mol = self.view.molecule
            if mol is not None and hasattr(self.view, "normalize_selection") and reason != "molecule_switch_empty_selection":
                self.view.normalize_selection(emit=False)
            selected = list(self.view.selected_atoms)
            if mol is None:
                self.selection_label.setText("分子が読み込まれていません")
                self._set_controls(False, False, False, False)
                return

            # Be defensive against stale selection indices after undo/redo or atom
            # deletion.  The view also normalizes selection, but this panel should
            # never assume external state is already valid.
            selected = [int(idx) for idx in selected if 0 <= int(idx) < len(mol.atoms)]
            if selected != self.view.selected_atoms:
                self.view.selected_atoms = selected

            if not selected:
                self.selection_label.setText("原子は選択されていません")
                self._set_controls(False, False, False, False)
                return
            if len(selected) <= 12:
                parts = [f"{idx + 1}:{mol.atoms[idx].symbol}" for idx in selected]
                self.selection_label.setText("選択原子: " + "  →  ".join(parts))
            else:
                self.selection_label.setText(f"選択原子: {len(selected)} 個")

            self._set_controls(len(selected) >= 2, len(selected) >= 3, len(selected) >= 4, len(selected) >= 2)
            blocker1 = QtCore.QSignalBlocker(self.distance_spin)
            blocker2 = QtCore.QSignalBlocker(self.angle_spin)
            blocker3 = QtCore.QSignalBlocker(self.dihedral_spin)
            try:
                if len(selected) >= 2:
                    i, j = selected[-2], selected[-1]
                    self.distance_spin.setValue(distance(mol.atoms[i], mol.atoms[j]))
                if len(selected) >= 3:
                    i, j, k = selected[-3], selected[-2], selected[-1]
                    self.angle_spin.setValue(angle_deg(mol.atoms[i], mol.atoms[j], mol.atoms[k]))
                if len(selected) >= 4:
                    i, j, k, l = selected[-4], selected[-3], selected[-2], selected[-1]
                    self.dihedral_spin.setValue(dihedral_deg(mol.atoms[i], mol.atoms[j], mol.atoms[k], mol.atoms[l]))
            finally:
                del blocker1, blocker2, blocker3

    def _set_controls(self, distance_enabled: bool, angle_enabled: bool, dihedral_enabled: bool, bond_enabled: bool) -> None:
        for w in (self.distance_spin, self.distance_apply):
            w.setEnabled(distance_enabled)
        for w in (self.angle_spin, self.angle_apply):
            w.setEnabled(angle_enabled)
        for w in (self.dihedral_spin, self.dihedral_apply):
            w.setEnabled(dihedral_enabled)
        for w in (self.bond_order_combo, self.bond_order_apply):
            w.setEnabled(bond_enabled)

    def apply_distance(self) -> None:
        mol = self.view.molecule
        if mol is None or len(self.view.selected_atoms) < 2:
            return
        self.view.begin_edit()
        i, j = self.view.selected_atoms[-2], self.view.selected_atoms[-1]
        set_distance(mol, i, j, self.distance_spin.value())
        self.view.update_geometry_after_edit()

    def apply_angle(self) -> None:
        mol = self.view.molecule
        if mol is None or len(self.view.selected_atoms) < 3:
            return
        self.view.begin_edit()
        i, j, k = self.view.selected_atoms[-3], self.view.selected_atoms[-2], self.view.selected_atoms[-1]
        set_angle(mol, i, j, k, self.angle_spin.value())
        self.view.update_geometry_after_edit()

    def apply_dihedral(self) -> None:
        mol = self.view.molecule
        if mol is None or len(self.view.selected_atoms) < 4:
            return
        self.view.begin_edit()
        i, j, k, l = self.view.selected_atoms[-4], self.view.selected_atoms[-3], self.view.selected_atoms[-2], self.view.selected_atoms[-1]
        set_dihedral(mol, i, j, k, l, self.dihedral_spin.value())
        self.view.update_geometry_after_edit()

    def apply_bond_order(self) -> None:
        order = self.bond_order_combo.currentIndex() + 1
        ok = self.view.set_selected_bond_order(order)
        if not ok:
            QtWidgets.QMessageBox.information(self, "結合変更", "原子を2つ選択してください。")
