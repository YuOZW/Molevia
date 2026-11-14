from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.gaussian_postprocess import GaussianPostprocessOptions, build_gaussian_postprocess_plan
from molecule_editor.gui.app_icon import apply_app_icon


class GaussianPostprocessDialog(QtWidgets.QDialog):
    optionsAccepted = QtCore.Signal(object)

    def __init__(self, calc, profile, options: GaussianPostprocessOptions | None = None, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.calc = calc
        self.profile = profile
        self.options = options or GaussianPostprocessOptions()
        self.setWindowTitle("Gaussian FCHK／Cube後処理")
        self.resize(700, 460)
        outer = QtWidgets.QVBoxLayout(self)
        self.formchk_check = QtWidgets.QCheckBox("formchkを実行してFCHKを生成")
        self.formchk_check.setChecked(self.options.run_formchk)
        outer.addWidget(self.formchk_check)
        self.density_check = QtWidgets.QCheckBox("Density cubeを生成")
        self.esp_check = QtWidgets.QCheckBox("ESP cubeを生成")
        self.mo_edit = QtWidgets.QLineEdit(",".join(str(i) for i in self.options.mo_indices))
        self.mo_edit.setPlaceholderText("MO indexをカンマ区切り。例: 23,24")
        outer.addWidget(self.density_check)
        outer.addWidget(self.esp_check)
        outer.addWidget(QtWidgets.QLabel("MO Cube"))
        outer.addWidget(self.mo_edit)
        self.preview_edit = QtWidgets.QPlainTextEdit()
        self.preview_edit.setReadOnly(True)
        outer.addWidget(self.preview_edit, 1)
        for widget in [self.formchk_check, self.density_check, self.esp_check, self.mo_edit]:
            if isinstance(widget, QtWidgets.QLineEdit):
                widget.textChanged.connect(self._refresh)
            else:
                widget.toggled.connect(self._refresh)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self._refresh()

    def current_options(self) -> GaussianPostprocessOptions:
        requests = []
        if self.density_check.isChecked():
            requests.append("Density=SCF")
        if self.esp_check.isChecked():
            requests.append("Potential=SCF")
        mo_indices = []
        for token in self.mo_edit.text().replace(";", ",").split(","):
            token = token.strip()
            if token:
                try:
                    mo_indices.append(int(token))
                except ValueError:
                    pass
        return GaussianPostprocessOptions(self.formchk_check.isChecked(), tuple(requests), tuple(mo_indices))

    def _refresh(self) -> None:
        plan = build_gaussian_postprocess_plan(self.calc, self.profile, self.current_options())
        lines = ["Expected files:", *["- " + item for item in plan.expected_files], "", "Commands:", *plan.commands]
        self.preview_edit.setPlainText("\n".join(lines))

    def accept(self) -> None:  # noqa: D401 - Qt override
        self.optionsAccepted.emit(self.current_options())
        super().accept()


__all__ = ["GaussianPostprocessDialog"]
