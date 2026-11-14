from __future__ import annotations

from pathlib import Path

from PySide6 import QtWidgets

from molecule_editor.core.calculation_templates import (
    CalculationTemplate,
    CalculationTemplateLibrary,
    load_user_calculation_templates,
    save_default_template_id,
    save_user_calculation_templates,
    template_from_calculation_input,
)
from molecule_editor.gui.file_dialogs import get_open_file_name, get_save_file_name
from molecule_editor.gui.message_boxes import safe_warning


class CalculationSetupTemplatesMixin:
    def _ensure_template_library(self) -> CalculationTemplateLibrary:
        library = getattr(self, "_calculation_template_library", None)
        if library is None:
            library = CalculationTemplateLibrary.with_builtin()
            self._calculation_template_library = library
        return library

    def _create_template_box(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("計算テンプレート・プロファイル")
        layout = QtWidgets.QVBoxLayout(box)
        row = QtWidgets.QHBoxLayout()
        self.template_combo = QtWidgets.QComboBox()
        self.template_combo.setObjectName("calculation_template_selector")
        self.apply_template_button = QtWidgets.QPushButton("テンプレート適用")
        self.save_template_button = QtWidgets.QPushButton("現在設定をテンプレート保存...")
        self.load_templates_button = QtWidgets.QPushButton("テンプレート読込...")
        self.default_template_button = QtWidgets.QPushButton("既定に設定")
        self.apply_template_button.clicked.connect(self._apply_selected_calculation_template)
        self.save_template_button.clicked.connect(self._save_current_template_dialog)
        self.load_templates_button.clicked.connect(self._load_templates_dialog)
        self.default_template_button.clicked.connect(self._set_selected_template_as_default)
        row.addWidget(self.template_combo, 1)
        row.addWidget(self.apply_template_button)
        row.addWidget(self.save_template_button)
        row.addWidget(self.load_templates_button)
        row.addWidget(self.default_template_button)
        layout.addLayout(row)
        self.template_description_label = QtWidgets.QLabel()
        self.template_description_label.setObjectName("calculation_template_description")
        self.template_description_label.setWordWrap(True)
        layout.addWidget(self.template_description_label)
        self._refresh_calculation_template_combo()
        self.template_combo.currentIndexChanged.connect(self._refresh_template_description)
        return box

    def _refresh_calculation_template_combo(self) -> None:
        if not hasattr(self, "template_combo"):
            return
        library = self._ensure_template_library()
        current_id = self.template_combo.currentData() or library.default_template_id
        self.template_combo.blockSignals(True)
        self.template_combo.clear()
        for template in sorted(library.all_templates().values(), key=lambda t: (t.category.lower(), t.name.lower(), t.template_id)):
            prefix = "★ " if template.template_id == library.default_template_id else ""
            self.template_combo.addItem(prefix + template.name, template.template_id)
        if current_id:
            idx = self.template_combo.findData(current_id)
            if idx >= 0:
                self.template_combo.setCurrentIndex(idx)
        self.template_combo.blockSignals(False)
        self._refresh_template_description()

    def _refresh_template_description(self) -> None:
        if not hasattr(self, "template_description_label") or not hasattr(self, "template_combo"):
            return
        template_id = self.template_combo.currentData()
        if not template_id:
            self.template_description_label.setText("テンプレート未選択")
            return
        try:
            template = self._ensure_template_library().get(str(template_id))
        except Exception as exc:
            self.template_description_label.setText(str(exc))
            return
        self.template_description_label.setText(template.description or template.summary())

    def _selected_calculation_template(self) -> CalculationTemplate:
        template_id = self.template_combo.currentData() if hasattr(self, "template_combo") else ""
        return self._ensure_template_library().get(str(template_id))

    def _apply_selected_calculation_template(self) -> None:
        try:
            self._apply_calculation_template(self._selected_calculation_template())
        except Exception as exc:
            safe_warning(self, "計算テンプレート", exc)

    def _apply_calculation_template(self, template: CalculationTemplate) -> None:
        self._apply_profile_settings(template.settings)
        self._last_applied_calculation_template_id = template.template_id
        if hasattr(self, "_append_run_log"):
            self._append_run_log(f"計算テンプレートを適用しました: {template.name}\n")
        self._refresh_template_description()
        self.update_input_text()

    def apply_builtin_template(self, template_id: str) -> None:
        template = self._ensure_template_library().get(template_id)
        self._apply_calculation_template(template)
        if hasattr(self, "template_combo"):
            idx = self.template_combo.findData(template.template_id)
            if idx >= 0:
                self.template_combo.setCurrentIndex(idx)

    def save_current_template_to_path(self, path: str | Path, *, template_id: str, name: str) -> Path:
        template = template_from_calculation_input(self._current_calculation_input(), template_id=template_id, name=name)
        self._ensure_template_library().add_user_template(template)
        self._refresh_calculation_template_combo()
        return save_user_calculation_templates([template], path)

    def load_user_templates_from_path(self, path: str | Path) -> list[CalculationTemplate]:
        templates = load_user_calculation_templates(path)
        library = self._ensure_template_library()
        for template in templates:
            library.add_user_template(template)
        self._refresh_calculation_template_combo()
        return templates

    def _save_current_template_dialog(self) -> None:
        default_name = f"{self._safe_title()}_calculation_templates.json"
        path, _ = get_save_file_name(
            self,
            title="計算テンプレートを保存",
            suggested_name=default_name,
            file_filter="Molevia templates (*.json)",
        )
        if not path:
            return
        template_id = Path(path).stem
        try:
            self.save_current_template_to_path(path, template_id=template_id, name=template_id)
        except Exception as exc:
            safe_warning(self, "計算テンプレート保存", exc)

    def _load_templates_dialog(self) -> None:
        path, _ = get_open_file_name(
            self,
            title="計算テンプレートを読み込み",
            file_filter="Molevia templates (*.json)",
        )
        if not path:
            return
        try:
            self.load_user_templates_from_path(path)
        except Exception as exc:
            safe_warning(self, "計算テンプレート読込", exc)

    def _set_selected_template_as_default(self) -> None:
        try:
            template = self._selected_calculation_template()
            self._ensure_template_library().set_default_template_id(template.template_id)
            self._refresh_calculation_template_combo()
        except Exception as exc:
            safe_warning(self, "既定テンプレート", exc)

    def save_default_template_to_path(self, path: str | Path) -> Path:
        template = self._selected_calculation_template()
        self._ensure_template_library().set_default_template_id(template.template_id)
        self._refresh_calculation_template_combo()
        return save_default_template_id(template.template_id, path)
