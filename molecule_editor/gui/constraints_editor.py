from __future__ import annotations

"""Gaussian ModRedundant constraint/scan editor helpers."""

from dataclasses import dataclass, field
from typing import Sequence

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.modredundant import (
    ModRedundantAction,
    ModRedundantEntry,
    entry_from_molecule_selection,
    entries_from_text,
    human_summary,
)
from molecule_editor.core.models import Molecule
from molecule_editor.core.structure_editing import valid_atom_indices
from molecule_editor.gui.message_boxes import safe_warning


@dataclass
class ConstraintsEditorModel:
    molecule: Molecule | None = None
    entries: list[ModRedundantEntry] = field(default_factory=list)

    def load_text(self, text: str) -> None:
        self.entries = entries_from_text(text)

    def add_from_selection(
        self,
        atom_indices: Sequence[int],
        *,
        action: str | ModRedundantAction = ModRedundantAction.FREEZE,
        steps: int | None = None,
        step_size: float | None = None,
    ) -> ModRedundantEntry:
        if self.molecule is not None:
            entry = entry_from_molecule_selection(self.molecule, atom_indices, action=action, steps=steps, step_size=step_size)
        else:
            from molecule_editor.core.modredundant import entry_from_selection

            entry = entry_from_selection(atom_indices, action=action, steps=steps, step_size=step_size)
        self.entries.append(entry)
        return entry

    def add_constraint_from_selection(self, atom_indices: Sequence[int]) -> ModRedundantEntry:
        """Add a freeze/constraint ModRedundant entry from 1-4 selected atoms."""

        return self.add_from_selection(atom_indices, action=ModRedundantAction.FREEZE)

    def add_scan_from_selection(self, atom_indices: Sequence[int], *, steps: int, step_size: float) -> ModRedundantEntry:
        """Add a relaxed scan entry from 2-4 selected atoms."""

        if len(tuple(atom_indices)) < 2:
            raise ValueError("Scanには2、3、または4個の選択原子が必要です")
        return self.add_from_selection(atom_indices, action=ModRedundantAction.SCAN, steps=steps, step_size=step_size)

    def freeze_atom(self, atom_index: int) -> ModRedundantEntry:
        """Freeze a single atom via Gaussian Cartesian ModRedundant syntax."""

        return self.add_constraint_from_selection([int(atom_index)])

    def remove(self, row: int) -> None:
        del self.entries[int(row)]

    def as_text(self) -> str:
        return "\n".join(entry.to_gaussian_line() for entry in self.entries)

    def summaries(self) -> list[str]:
        return [human_summary(entry, self.molecule) for entry in self.entries]

    def has_scan_entries(self) -> bool:
        return any(entry.action == ModRedundantAction.SCAN for entry in self.entries)

    def preview_text(self) -> str:
        text = self.as_text()
        if not text.strip():
            return "ModRedundantプレビュー\n（項目なし）"
        return f"ModRedundantプレビュー\n{text}"


class ConstraintsEditorDialog(QtWidgets.QDialog):
    """Small dialog for creating Gaussian freeze/scan ModRedundant lines."""

    def __init__(self, molecule: Molecule | None = None, *, initial_text: str = "", selected_atoms: Sequence[int] = (), parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self.setWindowTitle("Gaussian 制約/Scan 作成")
        self.resize(640, 480)
        self.model = ConstraintsEditorModel(molecule)
        self.model.load_text(initial_text)
        self._n_atoms = len(molecule.atoms) if molecule is not None else 0

        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.atom_edit = QtWidgets.QLineEdit(" ".join(str(int(i) + 1) for i in selected_atoms))
        self.atom_edit.setObjectName("modredundant_atom_indices_editor")
        self.atom_edit.setPlaceholderText("1始まりの原子番号。例: 1 / 1 2 / 1 2 3 / 1 2 3 4")
        form.addRow("原子", self.atom_edit)

        self.action_combo = QtWidgets.QComboBox()
        self.action_combo.setObjectName("modredundant_action_selector")
        self.action_combo.addItem("固定", ModRedundantAction.FREEZE.value)
        self.action_combo.addItem("Scan", ModRedundantAction.SCAN.value)
        form.addRow("操作", self.action_combo)

        self.steps_spin = QtWidgets.QSpinBox()
        self.steps_spin.setObjectName("modredundant_scan_steps_editor")
        self.steps_spin.setRange(1, 10000)
        self.steps_spin.setValue(20)
        form.addRow("Scanステップ数", self.steps_spin)

        self.step_size_spin = QtWidgets.QDoubleSpinBox()
        self.step_size_spin.setObjectName("modredundant_scan_step_size_editor")
        self.step_size_spin.setRange(-360.0, 360.0)
        self.step_size_spin.setDecimals(6)
        self.step_size_spin.setValue(0.05)
        form.addRow("ステップ幅", self.step_size_spin)
        layout.addLayout(form)

        row = QtWidgets.QHBoxLayout()
        self.add_button = QtWidgets.QPushButton("追加")
        self.add_button.setObjectName("modredundant_add_entry_button")
        self.freeze_atom_button = QtWidgets.QPushButton("先頭原子を固定")
        self.freeze_atom_button.setObjectName("modredundant_freeze_atom_button")
        self.remove_button = QtWidgets.QPushButton("選択行を削除")
        self.remove_button.setObjectName("modredundant_remove_entry_button")
        row.addWidget(self.add_button)
        row.addWidget(self.freeze_atom_button)
        row.addWidget(self.remove_button)
        row.addStretch(1)
        layout.addLayout(row)

        self.list_widget = QtWidgets.QListWidget()
        self.list_widget.setObjectName("modredundant_entries_list")
        layout.addWidget(self.list_widget, 1)

        self.preview_edit = QtWidgets.QPlainTextEdit()
        self.preview_edit.setObjectName("modredundant_preview")
        self.preview_edit.setReadOnly(True)
        self.preview_edit.setMaximumHeight(120)
        layout.addWidget(self.preview_edit)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons)

        self.add_button.clicked.connect(self.add_entry_from_widgets)
        self.freeze_atom_button.clicked.connect(self.freeze_first_atom_from_widgets)
        self.remove_button.clicked.connect(self._remove_selected)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.action_combo.currentIndexChanged.connect(self._update_scan_enabled)
        self._update_scan_enabled()
        self._refresh()

    def _parse_atoms(self) -> list[int]:
        text = self.atom_edit.text().replace(",", " ")
        atoms: list[int] = []
        for token in text.split():
            atoms.append(int(token) - 1)
        if self._n_atoms:
            atoms = valid_atom_indices(self.model.molecule, atoms)  # type: ignore[arg-type]
        return atoms

    def add_entry_from_widgets(self) -> None:
        try:
            action = ModRedundantAction.normalize(self.action_combo.currentData())
            if action == ModRedundantAction.SCAN:
                self.model.add_scan_from_selection(
                    self._parse_atoms(),
                    steps=self.steps_spin.value(),
                    step_size=self.step_size_spin.value(),
                )
            else:
                self.model.add_constraint_from_selection(self._parse_atoms())
        except Exception as exc:
            safe_warning(self, "制約/Scan 作成", str(exc))
            return
        self._refresh()

    # Backward-compatible private slot name used by earlier tests/manual wiring.
    def _add_entry(self) -> None:
        self.add_entry_from_widgets()

    def freeze_first_atom_from_widgets(self) -> None:
        try:
            atoms = self._parse_atoms()
            if not atoms:
                raise ValueError("原子を固定するには少なくとも1個の原子を選択してください")
            self.model.freeze_atom(atoms[0])
        except Exception as exc:
            safe_warning(self, "原子固定", str(exc))
            return
        self._refresh()

    def _remove_selected(self) -> None:
        row = self.list_widget.currentRow()
        if row >= 0:
            self.model.remove(row)
            self._refresh()

    def _refresh(self) -> None:
        self.list_widget.clear()
        self.list_widget.addItems(self.model.summaries())
        self.preview_edit.setPlainText(self.model.preview_text())

    def _update_scan_enabled(self) -> None:
        enabled = ModRedundantAction.normalize(self.action_combo.currentData()) == ModRedundantAction.SCAN
        self.steps_spin.setEnabled(enabled)
        self.step_size_spin.setEnabled(enabled)

    def text(self) -> str:
        return self.model.as_text()

    def has_scan_entries(self) -> bool:
        return self.model.has_scan_entries()
