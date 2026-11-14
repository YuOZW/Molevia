from __future__ import annotations

"""Small Gaussian route-builder dialog.

The heavy logic lives in :mod:`molecule_editor.core.gaussian_route_builder` so
this dialog remains a thin, optional Qt shell.
"""

from dataclasses import replace

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.calculation_input import GaussianOptions, JobType
from molecule_editor.core.gaussian_route_builder import build_gaussian_route, default_route_templates, route_template
from molecule_editor.gui.app_icon import apply_app_icon


_ROUTE_TEMPLATE_DISPLAY_LABELS = {
    "td_after_opt": "最適化構造後のTD",
    "irc_forward": "IRC（Forward）",
    "nmr": "NMR遮蔽",
    "pop_full_stable": "Population解析 + 安定性確認",
}


class GaussianRouteBuilderDialog(QtWidgets.QDialog):
    routeAccepted = QtCore.Signal(object, object)  # JobType, GaussianOptions

    def __init__(self, job_type: JobType, options: GaussianOptions, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.job_type = job_type
        self.options = options
        self.setWindowTitle("Gaussian Routeビルダー")
        self.resize(720, 520)
        outer = QtWidgets.QVBoxLayout(self)
        row = QtWidgets.QHBoxLayout()
        self.template_combo = QtWidgets.QComboBox()
        self.template_combo.addItem("現在の設定", "")
        for template in default_route_templates():
            self.template_combo.addItem(_ROUTE_TEMPLATE_DISPLAY_LABELS.get(template.template_id, template.label), template.template_id)
        self.apply_template_button = QtWidgets.QPushButton("テンプレートを適用")
        self.apply_template_button.clicked.connect(self._apply_template)
        row.addWidget(QtWidgets.QLabel("テンプレート"))
        row.addWidget(self.template_combo, 1)
        row.addWidget(self.apply_template_button)
        outer.addLayout(row)
        self.custom_keywords_edit = QtWidgets.QLineEdit(" ".join(options.extra_keywords))
        self.custom_keywords_edit.setPlaceholderText("追加するGaussianキーワード。例: NoSymm Stable=Opt")
        self.custom_keywords_edit.textChanged.connect(self._refresh_preview)
        outer.addWidget(self.custom_keywords_edit)
        self.preview_edit = QtWidgets.QPlainTextEdit()
        self.preview_edit.setReadOnly(True)
        outer.addWidget(self.preview_edit, 1)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self._refresh_preview()

    def _apply_template(self) -> None:
        template_id = self.template_combo.currentData()
        if not template_id:
            return
        template = route_template(str(template_id))
        self.job_type = template.job_type
        self.options = template.options
        self.custom_keywords_edit.setText(" ".join(self.options.extra_keywords))
        self._refresh_preview()

    def _options_with_custom_keywords(self) -> GaussianOptions:
        extras = tuple(part.strip() for part in self.custom_keywords_edit.text().split() if part.strip())
        return replace(self.options, extra_keywords=extras)

    def _refresh_preview(self) -> None:
        result = build_gaussian_route(self.job_type, self._options_with_custom_keywords())
        self.preview_edit.setPlainText(result.summary_text())

    def accept(self) -> None:  # noqa: D401 - Qt override
        self.routeAccepted.emit(self.job_type, self._options_with_custom_keywords())
        super().accept()


__all__ = ["GaussianRouteBuilderDialog"]
