"""Existing crystal-window controls for external grids and surfaces."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.gui.file_dialogs import get_open_file_name
from molecule_editor.gui.message_boxes import safe_warning


EXTERNAL_FIELD_FILTER = "外部格子場・等値面 (*.cube *.cub *.vtp)"


def _diagnostic_text(layer: dict, molecule) -> str:
    lines = []
    cached = molecule.metadata.get("_crystal_external_field_diagnostics") or {}
    for item in cached.get(layer.get("id"), layer.get("issues") or ()):
        lines.append(str(item.get("message", item)) if isinstance(item, dict) else str(item))
    for item in (layer.get("hirshfeld") or {}).get("diagnostics", ()):
        lines.append(str(item.get("message", item)) if isinstance(item, dict) else str(item))
    return "\n".join(lines) or "座標・出典の照合で問題は報告されていません。"


def _saved_settings(layer: dict) -> dict:
    settings = deepcopy(layer.get("display") or {})
    settings.update(layer.get("settings") or {})
    analysis = layer.get("hirshfeld") or {}
    if analysis.get("status") == "verified":
        settings["scalar_range"] = analysis["display_range"]
    for key, source in (("name", "name"), ("quantity", "quantity"), ("scalar_unit", "source_scalar_unit"),
                        ("coordinate_system", "coordinate_system"), ("coordinate_unit", "source_coordinate_units"),
                        ("provenance", "provenance")):
        if source in layer:
            settings[key] = deepcopy(layer[source])
    for key in ("matrix", "translation", "reason"):
        if key in (layer.get("transform") or {}):
            settings[key] = deepcopy(layer["transform"][key])
    settings["dataset_index"] = (layer.get("source_details") or {}).get("dataset_index", 0)
    expected = (layer.get("declared_target") or {}).get("source_sha256")
    if expected:
        settings["target_hash"] = expected
    return settings


def _settings_dialog(parent, *, saved=None, layer=None):
    saved = saved or {}
    current_display = (layer or {}).get("display") or {}
    use_d_norm = ((layer or {}).get("hirshfeld") or {}).get("status") == "verified"
    dialog = QtWidgets.QDialog(parent)
    dialog.setWindowTitle("外部場の座標・物理量・表示")
    layout = QtWidgets.QVBoxLayout(dialog)
    scroll = QtWidgets.QScrollArea(dialog)
    scroll.setWidgetResizable(True)
    content = QtWidgets.QWidget(scroll)
    form = QtWidgets.QFormLayout(content)
    scroll.setWidget(content)
    layout.addWidget(scroll)
    name = QtWidgets.QLineEdit(str(saved.get("name", "")), dialog)
    name.setObjectName("external_field_name")
    form.addRow("レイヤー名", name)
    combos = {}
    specifications = (
        ("quantity", "物理量", (("ファイルの定義を使用", None), ("不明", "unknown"), ("電子密度", "electron_density"),
                                  ("静電ポテンシャル", "electrostatic_potential"), ("差Fourier", "difference_fourier"))),
        ("scalar_unit", "値の単位", (("ファイルの定義を使用", None), ("不明", "unknown"), ("e/Å³", "e/angstrom^3"), ("e/bohr³", "e/bohr^3"),
                                       ("V", "V"), ("hartree/e", "hartree/e"))),
        ("coordinate_system", "座標系", (("ファイルの定義を使用", None), ("不明", "unknown"),
                                           ("Cartesian", "cartesian"), ("分数座標", "fractional"))),
        ("coordinate_unit", "座標の単位", (("ファイルの定義を使用", None), ("不明", "unknown"),
                                          ("Å", "angstrom"), ("bohr", "bohr"))),
    )
    for key, label, choices in specifications:
        control = QtWidgets.QComboBox(dialog)
        control.setObjectName(f"external_field_{key}")
        for text, value in choices:
            control.addItem(text, value)
        control.setCurrentIndex(max(0, control.findData(saved.get(key))))
        form.addRow(label, control)
        combos[key] = control
    isovalue = QtWidgets.QDoubleSpinBox(dialog)
    isovalue.setObjectName("external_field_isovalue")
    isovalue.setDecimals(8)
    isovalue.setRange(-1e10, 1e10)
    iso = saved.get("isovalue")
    default_iso = current_display.get("isovalue")
    isovalue.setValue(iso if iso is not None else default_iso if default_iso is not None else 0.05)
    form.addRow("等値値", isovalue)
    auto_iso = QtWidgets.QCheckBox("等値値にファイルの定義または値範囲の中央を使用", dialog)
    auto_iso.setObjectName("external_field_auto_iso")
    auto_iso.setChecked(iso is None)
    auto_iso.toggled.connect(lambda checked: isovalue.setEnabled(not checked))
    isovalue.setEnabled(not auto_iso.isChecked())
    form.addRow(auto_iso)
    if layer is not None and layer.get("kind") == "mesh":
        isovalue.setEnabled(False)
        auto_iso.setEnabled(False)
    opacity = QtWidgets.QDoubleSpinBox(dialog)
    opacity.setObjectName("external_field_opacity")
    opacity.setRange(0, 1)
    opacity.setSingleStep(.05)
    opacity.setValue(float(saved.get("opacity", .55)))
    form.addRow("不透明度", opacity)
    color = QtGui.QColor(*(saved.get("color") or (70, 140, 220)))
    color_button = QtWidgets.QPushButton(color.name(), dialog)

    def choose_color():
        nonlocal color
        answer = QtWidgets.QColorDialog.getColor(color, dialog, "外部場の色")
        if answer.isValid():
            color = answer
            color_button.setText(color.name())

    color_button.clicked.connect(choose_color)
    form.addRow("面の色", color_button)
    color_mode = QtWidgets.QComboBox(dialog)
    color_mode.setObjectName("external_field_color_mode")
    color_mode.addItem("値による色分け", "scalar")
    color_mode.addItem("指定した単色", "solid")
    color_mode.setCurrentIndex(max(0, color_mode.findData(saved.get("color_mode", "scalar"))))
    form.addRow("色の適用", color_mode)
    if use_d_norm:
        color_button.setEnabled(False)
        color_mode.clear()
        color_mode.addItem("d_norm（無次元）による色分け", "scalar")
        color_mode.setEnabled(False)
    visible = QtWidgets.QCheckBox("表示する", dialog)
    visible.setObjectName("external_field_visible")
    visible.setChecked(bool(saved.get("visible", True)))
    form.addRow(visible)
    colorbar = QtWidgets.QCheckBox("値の範囲とカラーバーを表示", dialog)
    colorbar.setObjectName("external_field_colorbar")
    colorbar.setChecked(bool(saved.get("colorbar", True)))
    form.addRow(colorbar)
    scalar_range = saved.get("scalar_range") or current_display.get("scalar_range") or (-1, 1)
    limits = []
    for index, title in enumerate(("色の下限", "色の上限")):
        field = QtWidgets.QDoubleSpinBox(dialog)
        field.setObjectName(f"external_field_range_{index}")
        field.setDecimals(8)
        field.setRange(-1e10, 1e10)
        field.setValue(float(scalar_range[index]))
        form.addRow(title, field)
        limits.append(field)
    auto_range = QtWidgets.QCheckBox("d_normの既定範囲を使う" if use_d_norm else "色の範囲をデータから決める", dialog)
    auto_range.setObjectName("external_field_auto_range")
    auto_range.setChecked(saved.get("scalar_range") is None)
    auto_range.toggled.connect(lambda checked: [field.setEnabled(not checked) for field in limits])
    for field in limits:
        field.setEnabled(not auto_range.isChecked())
    form.addRow(auto_range)
    dataset = QtWidgets.QSpinBox(dialog)
    dataset.setObjectName("external_field_dataset")
    dataset.setRange(0, 10000)
    dataset.setValue(int(saved.get("dataset_index", 0)))
    dataset.setEnabled(layer is None)
    form.addRow("Cubeデータセット番号（0から）", dataset)
    target_hash = QtWidgets.QLineEdit(str(saved.get("target_hash") or ""), dialog)
    target_hash.setObjectName("external_field_target_hash")
    form.addRow("対象構造SHA-256（不明なら空欄）", target_hash)
    matrix = QtWidgets.QLineEdit(json.dumps(saved.get("matrix") or [[1, 0, 0], [0, 1, 0], [0, 0, 1]]), dialog)
    matrix.setObjectName("external_field_matrix")
    form.addRow("座標補正行列（3×3 JSON）", matrix)
    translation = QtWidgets.QLineEdit(json.dumps(saved.get("translation") or [0, 0, 0]), dialog)
    translation.setObjectName("external_field_translation")
    form.addRow("Cartesian並進 / Å（JSON）", translation)
    reason = QtWidgets.QLineEdit(str(saved.get("reason") or ""), dialog)
    reason.setObjectName("external_field_reason")
    form.addRow("補正の根拠", reason)
    provenance = QtWidgets.QPlainTextEdit(dialog)
    provenance.setObjectName("external_field_provenance")
    provenance.setPlainText(json.dumps(saved.get("provenance") or {}, ensure_ascii=False))
    provenance.setPlaceholderText('{"method":"...", "scattering_species":"...", "data_source":"..."}')
    provenance.setMaximumHeight(85)
    form.addRow("計算・測定の出典（JSON）", provenance)
    if layer is not None:
        note = QtWidgets.QPlainTextEdit(json.dumps({key: layer[key] for key in
                                                  ("source", "quantity", "scalar_unit", "coordinate_system", "coordinate_unit", "diagnostics")
                                                  if key in layer}, ensure_ascii=False, default=str), dialog)
        note.setReadOnly(True)
        note.setMaximumHeight(100)
        form.addRow("読込情報", note)
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    available = dialog.screen().availableGeometry()
    dialog.resize(min(700, available.width() - 40), min(830, available.height() - 60))
    if dialog.exec() != QtWidgets.QDialog.Accepted:
        return None
    try:
        result = {key: control.currentData() for key, control in combos.items() if control.currentData() is not None}
        source = json.loads(provenance.toPlainText())
        if not isinstance(source, dict):
            raise ValueError("出典はJSONオブジェクトで入力してください。")
        result.update(name=name.text().strip(), isovalue=isovalue.value(), opacity=opacity.value(), color=list(color.getRgb()[:3]),
                      visible=visible.isChecked(), colorbar=colorbar.isChecked(), scalar_range=[field.value() for field in limits],
                      color_mode=str(color_mode.currentData()),
                      dataset_index=dataset.value(), matrix=json.loads(matrix.text()), translation=json.loads(translation.text()),
                      reason=reason.text().strip(), provenance=source)
        if target_hash.text().strip():
            result["target_hash"] = target_hash.text().strip()
        if auto_iso.isChecked():
            result["isovalue"] = None
        if auto_range.isChecked():
            result["scalar_range"] = None
        return result
    except (ValueError, TypeError) as exc:
        safe_warning(parent, "外部場の設定", f"座標補正または出典のJSONを確認してください。{exc}")
        return None


class _WindowBridge(QtCore.QObject):
    def __init__(self, window):
        super().__init__(window)
        from molecule_editor.gui.crystal_external_field_jobs import ExternalFieldController

        self.window = window
        self.controller = ExternalFieldController(self, is_current=lambda mol: window.view.molecule is mol,
                                                  selected_atoms=lambda: window.view.selected_atoms)
        self.progress = QtWidgets.QProgressDialog("外部場を読み込んでいます。", "キャンセル", 0, 0, window)
        self.progress.setWindowModality(QtCore.Qt.NonModal)
        self.progress.setAutoClose(False)
        self.progress.setAutoReset(False)
        self.progress.hide()
        self.progress.canceled.connect(self.controller.cancel)
        self.controller.started.connect(self._started)
        self.controller.progressChanged.connect(self._progress)
        self.controller.resultReady.connect(self._result)
        self.controller.idle.connect(self.progress.hide)
        window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self.window and event.type() == QtCore.QEvent.Close:
            self.controller.shutdown()
            self.progress.hide()
        return super().eventFilter(watched, event)

    def _started(self, _request_id):
        self.progress.reset()
        self.progress.setRange(0, 0)
        self.progress.show()

    def _progress(self, _request_id, current, total, phase):
        self.progress.setRange(0, total)
        self.progress.setValue(current)
        self.progress.setLabelText(f"外部場を処理しています。{phase}")

    def _result(self, result):
        if result.cancelled:
            self.window.statusBar().showMessage("外部場の処理をキャンセルしました。", 5000)
            return
        if result.stale:
            self.window.statusBar().showMessage("構造または表示が変更されたため、前の外部場の処理結果を破棄しました。", 6000)
            return
        if result.error:
            safe_warning(self.window, "外部場の読込・面生成", result.error)
            return
        if result.layer is not None:
            if not self.window._confirm_crystal_external_field_registration(result.layer, result.issues):
                self.window.statusBar().showMessage("外部場の追加・更新を取り消しました。", 5000)
                return
            if not self.controller.is_result_current(result):
                self.window.statusBar().showMessage("構造または表示が変更されたため、外部場の処理結果を破棄しました。", 6000)
                return
            result.molecule.metadata.setdefault("_crystal_external_field_diagnostics", {})[result.layer["id"]] = list(result.issues)
            self.window._commit_crystal_external_field(result.molecule, result.layer)
            if result.operation == "hirshfeld_import":
                self.window.show_crystal_hirshfeld_dialog(result.layer["id"])


class CrystalExternalFieldActionsMixin:
    def _confirm_crystal_external_field_registration(self, layer, issues):
        mismatches = [item for item in issues if item.get("code") in {"external_target_mismatch", "external_cell_mismatch"}]
        if not mismatches:
            return True
        confirmation = (layer.get("provenance") or {}).get("registration_confirmation")
        expected = {key: layer.get(key) for key in ("target", "declared_target", "declared_cell", "transform")}
        if isinstance(confirmation, dict) and confirmation.get("state") == expected and confirmation.get("reason"):
            return True
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("外部場の構造対応を確認")
        form = QtWidgets.QFormLayout(dialog)
        info = QtWidgets.QPlainTextEdit("\n".join(item["message"] for item in mismatches), dialog)
        info.setReadOnly(True)
        form.addRow(info)
        reason = QtWidgets.QLineEdit(dialog)
        reason.setObjectName("external_field_registration_reason")
        form.addRow("この構造へ重ねる根拠", reason)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Apply | QtWidgets.QDialogButtonBox.Cancel, parent=dialog)
        apply = buttons.button(QtWidgets.QDialogButtonBox.Apply)
        apply.setEnabled(False)
        reason.textChanged.connect(lambda text: apply.setEnabled(bool(text.strip())))
        apply.clicked.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return False
        layer.setdefault("provenance", {})["registration_confirmation"] = {"state": expected, "reason": reason.text().strip()}
        return True

    def _external_field_bridge(self):
        bridge = getattr(self, "_crystal_external_field_jobs", None)
        if bridge is None:
            bridge = _WindowBridge(self)
            self._crystal_external_field_jobs = bridge
        return bridge

    def import_crystal_external_field(self, path, settings=None):
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            raise ValueError("外部場を重ねる結晶構造を選択してください。")
        return self._external_field_bridge().controller.request(mol, "import", {"path": str(path), "settings": settings or {}})

    def import_crystal_hirshfeld(self, path, settings=None):
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol) or not self.view.selected_atoms:
            raise ValueError("Hirshfeld表面を対応付ける結晶分子を選択してください。")
        return self._external_field_bridge().controller.request(mol, "hirshfeld_import", {
            "path": str(path), "settings": settings or {}, "selection": tuple(sorted(self.view.selected_atoms)),
        })

    def import_crystal_hirshfeld_dialog(self):
        if not self._is_crystal_molecule() or not self.view.selected_atoms:
            self.statusBar().showMessage("Hirshfeld表面を対応付ける結晶分子を選択してください。", 6000)
            return
        path, _ = get_open_file_name(self, title="Hirshfeld表面を開く", file_filter="Hirshfeld表面 (*.vtp)")
        if path:
            self.import_crystal_hirshfeld(path)

    def show_crystal_hirshfeld_dialog(self, layer_id=None):
        from molecule_editor.gui.crystal_hirshfeld import show_hirshfeld_dialog

        return show_hirshfeld_dialog(self, layer_id)

    def update_crystal_external_field(self, layer_id, settings):
        mol = self.view.molecule
        rows = [] if mol is None else mol.metadata.get("crystal_external_fields") or []
        layer = next((row for row in rows if row.get("id") == layer_id), None)
        if layer is None:
            raise ValueError("更新する外部場レイヤーが見つかりません。")
        payload = {"layer": layer, "settings": settings}
        if "hirshfeld" in layer:
            payload["selection"] = tuple(sorted(self.view.selected_atoms))
        return self._external_field_bridge().controller.request(mol, "regenerate", payload)

    def _commit_crystal_external_field(self, mol, layer):
        rows = list(mol.metadata.get("crystal_external_fields") or ())
        identifier = layer.get("id")
        existing = next((i for i, row in enumerate(rows) if row.get("id") == identifier), None)
        if existing is None:
            rows.append(layer)
        else:
            rows[existing] = layer
        mol.metadata["crystal_external_fields"] = rows
        mol.modified = True
        self.view.refresh_scene(reset_camera=False)
        self._refresh_crystal_hirshfeld_dialog()
        self._update_actions_enabled()
        status = _diagnostic_text(layer, mol).replace("\n", " / ")
        self.statusBar().showMessage(f"外部場の表示を更新しました。{status}", 10000)

    def import_crystal_external_field_dialog(self):
        if self.view.molecule is None or not self._is_crystal_molecule():
            return
        path, _ = get_open_file_name(self, title="結晶に重ねる外部場", file_filter=EXTERNAL_FIELD_FILTER)
        if not path:
            return
        settings = _settings_dialog(self, saved={"name": Path(path).stem})
        if settings is not None:
            self.import_crystal_external_field(path, settings)

    def _refresh_crystal_hirshfeld_dialog(self):
        if getattr(self, "_crystal_hirshfeld_dialog", None) is not None:
            from molecule_editor.gui.crystal_hirshfeld import refresh_hirshfeld_dialog

            refresh_hirshfeld_dialog(self)

    def show_crystal_external_fields_dialog(self):
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        rows = mol.metadata.get("crystal_external_fields") or []
        if not rows:
            self.statusBar().showMessage("外部場レイヤーはありません。外部場の読込から追加してください。", 6000)
            return
        names = [f"{index + 1}  {row.get('name') or (row.get('source') or {}).get('path') or row.get('id')}" for index, row in enumerate(rows)]
        name, ok = QtWidgets.QInputDialog.getItem(self, "外部場レイヤー", "設定するレイヤー", names, editable=False)
        if not ok:
            return
        layer = rows[names.index(name)]
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("外部場の照合結果")
        layout = QtWidgets.QVBoxLayout(dialog)
        info = QtWidgets.QPlainTextEdit(_diagnostic_text(layer, mol), dialog)
        info.setReadOnly(True)
        layout.addWidget(info)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close, parent=dialog)
        settings_button = buttons.addButton("座標・表示設定…", QtWidgets.QDialogButtonBox.ActionRole)
        remove_button = buttons.addButton("このレイヤーを削除", QtWidgets.QDialogButtonBox.DestructiveRole)
        inspect_button = buttons.addButton("出典を再照合", QtWidgets.QDialogButtonBox.ActionRole)
        settings_button.clicked.connect(lambda: dialog.done(1))
        remove_button.clicked.connect(lambda: dialog.done(2))
        inspect_button.clicked.connect(lambda: dialog.done(3))
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        answer = dialog.exec()
        if answer == 2:
            mol.metadata["crystal_external_fields"] = [row for row in rows if row is not layer]
            mol.modified = True
            self.view.refresh_scene(reset_camera=False)
            self._refresh_crystal_hirshfeld_dialog()
        elif answer == 1:
            settings = _settings_dialog(self, saved=_saved_settings(layer), layer=layer)
            if settings is not None:
                self.update_crystal_external_field(layer["id"], settings)
        elif answer == 3:
            self._external_field_bridge().controller.request(mol, "inspect", {"layer": layer})
