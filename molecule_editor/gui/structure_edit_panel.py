from __future__ import annotations

from typing import Optional

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.performance import perf_span

from molecule_editor.core.structure_editing import internal_coordinate_summary
from molecule_editor.gui.numeric_controls import disable_wheel


class StructureEditPanel(QtWidgets.QWidget):
    """GaussView-style local editing helper for ordinary molecule documents.

    The panel delegates geometry-changing operations to MainWindow so undo/redo,
    document capability checks, and VTK refresh behavior remain centralized.
    """

    def __init__(self, main_window, parent: Optional[QtWidgets.QWidget] = None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self.main_window = main_window
        self.view = main_window.view

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(8)

        self.status_label = QtWidgets.QLabel("原子は選択されていません")
        self.status_label.setWordWrap(True)
        self.status_label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status_label)

        internal_group = QtWidgets.QGroupBox("内部座標編集")
        internal_layout = QtWidgets.QGridLayout(internal_group)
        self.distance_button = QtWidgets.QPushButton("結合長...")
        self.angle_button = QtWidgets.QPushButton("結合角...")
        self.dihedral_button = QtWidgets.QPushButton("二面角...")
        self.bond_button = QtWidgets.QPushButton("結合...")
        self.select_molecule_button = QtWidgets.QPushButton("原子が属する分子全体を選択")
        internal_layout.addWidget(self.distance_button, 0, 0)
        internal_layout.addWidget(self.angle_button, 0, 1)
        internal_layout.addWidget(self.dihedral_button, 0, 2)
        internal_layout.addWidget(self.bond_button, 1, 0)
        internal_layout.addWidget(self.select_molecule_button, 1, 1, 1, 2)
        layout.addWidget(internal_group)

        transform_group = QtWidgets.QGroupBox("選択原子 / フラグメント操作")
        transform_layout = QtWidgets.QGridLayout(transform_group)

        self.dx_spin = self._make_spin(-1000.0, 1000.0, 0.0, 4, " Å")
        self.dy_spin = self._make_spin(-1000.0, 1000.0, 0.0, 4, " Å")
        self.dz_spin = self._make_spin(-1000.0, 1000.0, 0.0, 4, " Å")
        self.translate_button = QtWidgets.QPushButton("並進")
        transform_layout.addWidget(QtWidgets.QLabel("Δx"), 0, 0)
        transform_layout.addWidget(self.dx_spin, 0, 1)
        transform_layout.addWidget(QtWidgets.QLabel("Δy"), 0, 2)
        transform_layout.addWidget(self.dy_spin, 0, 3)
        transform_layout.addWidget(QtWidgets.QLabel("Δz"), 0, 4)
        transform_layout.addWidget(self.dz_spin, 0, 5)
        transform_layout.addWidget(self.translate_button, 0, 6)

        self.rotation_axis_combo = QtWidgets.QComboBox()
        self.rotation_axis_combo.addItem("X軸", (1.0, 0.0, 0.0))
        self.rotation_axis_combo.addItem("Y軸", (0.0, 1.0, 0.0))
        self.rotation_axis_combo.addItem("Z軸", (0.0, 0.0, 1.0))
        self.rotation_angle_spin = self._make_spin(-360.0, 360.0, 0.0, 3, " °")
        self.rotate_button = QtWidgets.QPushButton("重心周り回転")
        transform_layout.addWidget(QtWidgets.QLabel("回転軸"), 1, 0)
        transform_layout.addWidget(self.rotation_axis_combo, 1, 1, 1, 2)
        transform_layout.addWidget(QtWidgets.QLabel("角度"), 1, 3)
        transform_layout.addWidget(self.rotation_angle_spin, 1, 4, 1, 2)
        transform_layout.addWidget(self.rotate_button, 1, 6)

        self.bond_axis_angle_spin = self._make_spin(-360.0, 360.0, 0.0, 3, " °")
        self.bond_axis_side_combo = QtWidgets.QComboBox()
        self.bond_axis_side_combo.addItem("最後の2原子の第2側を回転", "j")
        self.bond_axis_side_combo.addItem("最後の2原子の第1側を回転", "i")
        self.bond_axis_rotate_button = QtWidgets.QPushButton("結合軸回転")
        transform_layout.addWidget(QtWidgets.QLabel("結合軸"), 2, 0)
        transform_layout.addWidget(self.bond_axis_side_combo, 2, 1, 1, 2)
        transform_layout.addWidget(QtWidgets.QLabel("角度"), 2, 3)
        transform_layout.addWidget(self.bond_axis_angle_spin, 2, 4, 1, 2)
        transform_layout.addWidget(self.bond_axis_rotate_button, 2, 6)
        layout.addWidget(transform_group)

        self.internal_text = QtWidgets.QPlainTextEdit()
        self.internal_text.setReadOnly(True)
        self.internal_text.setMinimumHeight(180)
        font = self.internal_text.font()
        font.setFamily("Cascadia Mono")
        font.setStyleHint(font.StyleHint.Monospace)
        font.setFixedPitch(True)
        self.internal_text.setFont(font)
        layout.addWidget(self.internal_text, 1)

        self.distance_button.clicked.connect(main_window.change_distance_dialog)
        self.angle_button.clicked.connect(main_window.change_angle_dialog)
        self.dihedral_button.clicked.connect(main_window.change_dihedral_dialog)
        self.bond_button.clicked.connect(main_window.change_selected_bond_order)
        self.select_molecule_button.clicked.connect(main_window.select_component_from_current_selection)
        self.translate_button.clicked.connect(self._apply_translate)
        self.rotate_button.clicked.connect(self._apply_rotate)
        self.bond_axis_rotate_button.clicked.connect(self._apply_bond_axis_rotate)

        self.view.selection_changed.connect(self.refresh)
        self.refresh()

    def _make_spin(self, minimum: float, maximum: float, value: float, decimals: int, suffix: str) -> QtWidgets.QDoubleSpinBox:
        spin = QtWidgets.QDoubleSpinBox(self)
        spin.setRange(float(minimum), float(maximum))
        spin.setDecimals(int(decimals))
        spin.setSingleStep(0.1 if suffix.strip() == "Å" else 5.0)
        spin.setValue(float(value))
        spin.setSuffix(suffix)
        disable_wheel(spin)
        return spin

    def _apply_translate(self) -> None:
        self.main_window.translate_selected_atoms(
            self.dx_spin.value(),
            self.dy_spin.value(),
            self.dz_spin.value(),
        )

    def _apply_rotate(self) -> None:
        self.main_window.rotate_selected_atoms(
            self.rotation_axis_combo.currentData(),
            self.rotation_angle_spin.value(),
        )

    def _apply_bond_axis_rotate(self) -> None:
        self.main_window.rotate_selected_fragment_around_bond(
            self.bond_axis_angle_spin.value(),
            self.bond_axis_side_combo.currentData(),
        )

    def refresh(self) -> None:
        selection_count = len(getattr(self.view, "selected_atoms", []) or [])
        reason = str(getattr(self.view, "_selection_changed_reason", "") or "selection")
        with perf_span("gui.selection.structure_edit_panel.refresh", selection_count=selection_count, reason=reason):
            mol = self.view.molecule
            selected = [int(i) for i in self.view.selected_atoms] if mol is not None else []
            if mol is None:
                self.status_label.setText("分子が読み込まれていません")
                self.internal_text.setPlainText("分子を読み込むと、内部座標を表示します。")
                self._set_all_enabled(False)
                return

            selected = [i for i in selected if 0 <= i < len(mol.atoms)]
            if not selected:
                self.status_label.setText("原子は選択されていません")
                self._set_selection_controls_enabled(False, selected_count=0)
                self.internal_text.setPlainText("原子を選択すると、内部座標を表示します。")
                return
            if len(selected) <= 16:
                self.status_label.setText("選択原子: " + "  →  ".join(f"{i + 1}:{mol.atoms[i].symbol}" for i in selected))
            else:
                self.status_label.setText(f"選択原子: {len(selected)} 個")

            caps = self.main_window._document_capabilities(mol)  # Centralized state gate.
            edit_enabled = bool(caps.geometry_editable and getattr(self.main_window, "_edit_mode_enabled", False))
            self._set_selection_controls_enabled(edit_enabled, selected_count=len(selected))
            self.internal_text.setPlainText(internal_coordinate_summary(mol, selected))

    def _set_selection_controls_enabled(self, edit_enabled: bool, *, selected_count: int) -> None:
        has_selection = selected_count > 0
        self.select_molecule_button.setEnabled(has_selection)
        self.distance_button.setEnabled(edit_enabled and selected_count >= 2)
        self.angle_button.setEnabled(edit_enabled and selected_count >= 3)
        self.dihedral_button.setEnabled(edit_enabled and selected_count >= 4)
        self.bond_button.setEnabled(edit_enabled and selected_count >= 2)
        self.translate_button.setEnabled(edit_enabled and has_selection)
        self.rotate_button.setEnabled(edit_enabled and has_selection)
        self.bond_axis_rotate_button.setEnabled(edit_enabled and selected_count >= 2)
        for widget in (
            self.dx_spin,
            self.dy_spin,
            self.dz_spin,
            self.rotation_axis_combo,
            self.rotation_angle_spin,
            self.bond_axis_angle_spin,
            self.bond_axis_side_combo,
        ):
            widget.setEnabled(edit_enabled and has_selection)
        self.bond_axis_angle_spin.setEnabled(edit_enabled and selected_count >= 2)
        self.bond_axis_side_combo.setEnabled(edit_enabled and selected_count >= 2)

    def _set_all_enabled(self, enabled: bool) -> None:
        for widget in self.findChildren(QtWidgets.QWidget):
            if widget is not self.internal_text:
                widget.setEnabled(enabled)
