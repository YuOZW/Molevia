from __future__ import annotations

from PySide6 import QtWidgets

from molecule_editor.core.modredundant import ModRedundantAction, entries_from_text
from molecule_editor.gui.constraints_editor import ConstraintsEditorDialog


class CalculationSetupConstraintsMixin:
    def _open_modredundant_editor(self) -> None:
        selected: list[int] = []
        parent = self.parent()
        view = getattr(parent, "view", None)
        if view is not None:
            selected = list(getattr(view, "selected_atoms", []) or [])
        dialog = ConstraintsEditorDialog(
            self.molecule,
            initial_text=self.scan_modredundant_edit.toPlainText(),
            selected_atoms=selected,
            parent=self,
        )
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self._apply_modredundant_text(dialog.text())

    def _apply_modredundant_text(self, text: str) -> None:
        """Apply ModRedundant text and keep Gaussian route/input preview synced."""

        self.scan_modredundant_edit.blockSignals(True)
        self.scan_modredundant_edit.setPlainText(str(text or ""))
        self.scan_modredundant_edit.blockSignals(False)
        self._sync_job_type_for_modredundant_text(text)
        self.update_input_text()

    def _sync_job_type_for_modredundant_text(self, text: str) -> None:
        """Switch to Scan when the ModRedundant block contains relaxed scans."""

        if not hasattr(self, "job_combo") or not hasattr(self, "program_combo"):
            return
        if self.program_combo.currentText() != "Gaussian":
            return
        entries = entries_from_text(text)
        has_scan = any(entry.action == ModRedundantAction.SCAN for entry in entries)
        if has_scan and self.job_combo.findText("Scan") >= 0 and self.job_combo.currentText() != "Scan":
            self.job_combo.blockSignals(True)
            self.job_combo.setCurrentText("Scan")
            self.job_combo.blockSignals(False)
            if hasattr(self, "_on_job_changed"):
                self._on_job_changed()
