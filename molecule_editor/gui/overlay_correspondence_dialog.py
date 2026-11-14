from __future__ import annotations

from typing import Callable, Sequence

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.models import Molecule
from molecule_editor.core.overlay import parse_correspondence_text, validate_overlay_correspondence


class OverlayCorrespondenceDialog(QtWidgets.QDialog):
    """Modeless correspondence editor that can capture atoms from the viewport."""

    def __init__(
        self,
        parent: QtWidgets.QWidget,
        *,
        reference: Molecule,
        mobile_candidates: Sequence[Molecule],
        show_source: Callable[[Molecule, Sequence[int]], None],
        current_selection: Callable[[], list[int]],
        create_overlay: Callable[[Molecule, Molecule, list[int], list[int]], bool],
        restore_original_view: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("対応原子を指定して重ね合わせ")
        self.setModal(False)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(720, 560)

        self.reference = reference
        self.mobile_candidates = list(mobile_candidates)
        self._show_source = show_source
        self._current_selection = current_selection
        self._create_overlay = create_overlay
        self._restore_original_view = restore_original_view
        self._completed = False
        self.reference_atoms: list[int] = []
        self.mobile_atoms: list[int] = []

        root = QtWidgets.QVBoxLayout(self)
        help_label = QtWidgets.QLabel(
            "参照構造と移動構造を表示し、対応させたい原子を同じ順序で選択してください。"
            "選択した順序は下の対応表で確認・変更できます。"
        )
        help_label.setWordWrap(True)
        root.addWidget(help_label)

        source_group = QtWidgets.QGroupBox("構造と画面選択")
        source_layout = QtWidgets.QGridLayout(source_group)
        source_layout.addWidget(QtWidgets.QLabel("参照構造"), 0, 0)
        self.reference_label = QtWidgets.QLabel(f"{reference.name} ({len(reference.atoms)} atoms)")
        source_layout.addWidget(self.reference_label, 0, 1)
        self.show_reference_button = QtWidgets.QPushButton("参照構造を表示")
        self.capture_reference_button = QtWidgets.QPushButton("現在の選択を参照原子として取り込む")
        source_layout.addWidget(self.show_reference_button, 0, 2)
        source_layout.addWidget(self.capture_reference_button, 0, 3)

        source_layout.addWidget(QtWidgets.QLabel("移動構造"), 1, 0)
        self.mobile_combo = QtWidgets.QComboBox()
        for mol in self.mobile_candidates:
            self.mobile_combo.addItem(f"{mol.name} ({len(mol.atoms)} atoms)")
        source_layout.addWidget(self.mobile_combo, 1, 1)
        self.show_mobile_button = QtWidgets.QPushButton("移動構造を表示")
        self.capture_mobile_button = QtWidgets.QPushButton("現在の選択を移動原子として取り込む")
        source_layout.addWidget(self.show_mobile_button, 1, 2)
        source_layout.addWidget(self.capture_mobile_button, 1, 3)
        root.addWidget(source_group)

        manual_group = QtWidgets.QGroupBox("原子番号を手入力する場合")
        manual_layout = QtWidgets.QGridLayout(manual_group)
        self.reference_edit = QtWidgets.QLineEdit()
        self.mobile_edit = QtWidgets.QLineEdit()
        self.reference_edit.setPlaceholderText("例: 1 2 3 8-12")
        self.mobile_edit.setPlaceholderText("例: 1 2 4 8-12")
        manual_layout.addWidget(QtWidgets.QLabel("参照側"), 0, 0)
        manual_layout.addWidget(self.reference_edit, 0, 1)
        manual_layout.addWidget(QtWidgets.QLabel("移動側"), 1, 0)
        manual_layout.addWidget(self.mobile_edit, 1, 1)
        self.apply_manual_button = QtWidgets.QPushButton("手入力を対応表へ反映")
        manual_layout.addWidget(self.apply_manual_button, 0, 2, 2, 1)
        root.addWidget(manual_group)

        self.table = QtWidgets.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["#", "参照", "元素", "移動", "元素"])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        root.addWidget(self.table, 1)

        row_buttons = QtWidgets.QHBoxLayout()
        self.up_button = QtWidgets.QPushButton("上へ")
        self.down_button = QtWidgets.QPushButton("下へ")
        self.delete_button = QtWidgets.QPushButton("行を削除")
        self.clear_button = QtWidgets.QPushButton("クリア")
        for button in (self.up_button, self.down_button, self.delete_button, self.clear_button):
            row_buttons.addWidget(button)
        row_buttons.addStretch(1)
        root.addLayout(row_buttons)

        self.validation_label = QtWidgets.QLabel()
        self.validation_label.setWordWrap(True)
        root.addWidget(self.validation_label)

        buttons = QtWidgets.QDialogButtonBox()
        self.overlay_button = buttons.addButton("重ね合わせを実行", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        self.close_button = buttons.addButton("キャンセル", QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        root.addWidget(buttons)

        self.show_reference_button.clicked.connect(self._show_reference)
        self.show_mobile_button.clicked.connect(self._show_mobile)
        self.capture_reference_button.clicked.connect(self._capture_reference)
        self.capture_mobile_button.clicked.connect(self._capture_mobile)
        self.mobile_combo.currentIndexChanged.connect(self._mobile_changed)
        self.apply_manual_button.clicked.connect(self._apply_manual)
        self.up_button.clicked.connect(lambda: self._move_selected_row(-1))
        self.down_button.clicked.connect(lambda: self._move_selected_row(1))
        self.delete_button.clicked.connect(self._delete_selected_row)
        self.clear_button.clicked.connect(self._clear_pairs)
        self.overlay_button.clicked.connect(self._run_overlay)
        self.close_button.clicked.connect(self.reject)

        default_n = min(len(reference.atoms), len(self._mobile().atoms), 12)
        if default_n >= 3:
            self.reference_edit.setText(f"1-{default_n}")
            self.mobile_edit.setText(f"1-{default_n}")
        self._refresh_table()

    def _mobile(self) -> Molecule:
        return self.mobile_candidates[max(0, self.mobile_combo.currentIndex())]

    def _show_reference(self) -> None:
        self._show_source(self.reference, self.reference_atoms)

    def _show_mobile(self) -> None:
        self._show_source(self._mobile(), self.mobile_atoms)

    def _capture_reference(self) -> None:
        if getattr(self.parent(), "view", None) is not None and self.parent().view.molecule is not self.reference:
            QtWidgets.QMessageBox.information(self, "参照原子", "先に「参照構造を表示」を押してから原子を選択してください。")
            return
        self.reference_atoms = list(self._current_selection())
        self._refresh_table()

    def _capture_mobile(self) -> None:
        mobile = self._mobile()
        if getattr(self.parent(), "view", None) is not None and self.parent().view.molecule is not mobile:
            QtWidgets.QMessageBox.information(self, "移動原子", "先に「移動構造を表示」を押してから原子を選択してください。")
            return
        self.mobile_atoms = list(self._current_selection())
        self._refresh_table()

    def _mobile_changed(self, _index: int) -> None:
        self.mobile_atoms = []
        self._refresh_table()

    def _apply_manual(self) -> None:
        try:
            ref_ids, mob_ids = parse_correspondence_text(
                self.reference_edit.text(), self.mobile_edit.text(), len(self.reference.atoms), len(self._mobile().atoms)
            )
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "対応原子", str(exc))
            return
        self.reference_atoms = list(ref_ids)
        self.mobile_atoms = list(mob_ids)
        self._refresh_table()

    def _move_selected_row(self, delta: int) -> None:
        row = self.table.currentRow()
        target = row + int(delta)
        pair_count = min(len(self.reference_atoms), len(self.mobile_atoms))
        if row < 0 or target < 0 or target >= pair_count:
            return
        for values in (self.reference_atoms, self.mobile_atoms):
            values[row], values[target] = values[target], values[row]
        self._refresh_table(select_row=target)

    def _delete_selected_row(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        if row < len(self.reference_atoms):
            self.reference_atoms.pop(row)
        if row < len(self.mobile_atoms):
            self.mobile_atoms.pop(row)
        self._refresh_table(select_row=min(row, self.table.rowCount() - 2))

    def _clear_pairs(self) -> None:
        self.reference_atoms.clear()
        self.mobile_atoms.clear()
        self._refresh_table()

    def _refresh_table(self, *, select_row: int = -1) -> None:
        mobile = self._mobile()
        count = max(len(self.reference_atoms), len(self.mobile_atoms))
        self.table.setRowCount(count)
        for row in range(count):
            ri = self.reference_atoms[row] if row < len(self.reference_atoms) else None
            mi = self.mobile_atoms[row] if row < len(self.mobile_atoms) else None
            values = [
                str(row + 1),
                str(ri + 1) if ri is not None else "—",
                self.reference.atoms[ri].symbol if ri is not None and 0 <= ri < len(self.reference.atoms) else "—",
                str(mi + 1) if mi is not None else "—",
                mobile.atoms[mi].symbol if mi is not None and 0 <= mi < len(mobile.atoms) else "—",
            ]
            for col, text in enumerate(values):
                self.table.setItem(row, col, QtWidgets.QTableWidgetItem(text))
        if 0 <= select_row < count:
            self.table.selectRow(select_row)
        self._refresh_validation()

    def _refresh_validation(self) -> None:
        result = validate_overlay_correspondence(self.reference, self._mobile(), self.reference_atoms, self.mobile_atoms)
        self.overlay_button.setEnabled(result.valid)
        messages: list[str] = []
        if result.errors:
            messages.append("実行不可: " + " / ".join(result.errors))
        elif result.warnings:
            messages.append("注意: " + " / ".join(result.warnings))
        else:
            messages.append(f"対応原子: {len(result.reference_atoms)}個")
        self.validation_label.setText("\n".join(messages))

    def _run_overlay(self) -> None:
        result = validate_overlay_correspondence(self.reference, self._mobile(), self.reference_atoms, self.mobile_atoms)
        if not result.valid:
            QtWidgets.QMessageBox.warning(self, "対応原子重ね合わせ", "\n".join(result.errors))
            return
        if result.warnings:
            reply = QtWidgets.QMessageBox.warning(
                self,
                "対応原子の確認",
                "\n".join(result.warnings) + "\n\nこの対応で重ね合わせを続行しますか？",
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
                QtWidgets.QMessageBox.StandardButton.No,
            )
            if reply != QtWidgets.QMessageBox.StandardButton.Yes:
                return
        if self._create_overlay(self.reference, self._mobile(), list(result.reference_atoms), list(result.mobile_atoms)):
            self._completed = True
            self.accept()

    def reject(self) -> None:
        if not self._completed:
            self._restore_original_view()
        super().reject()
