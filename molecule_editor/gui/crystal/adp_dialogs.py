from __future__ import annotations

from PySide6 import QtGui, QtWidgets


def show_ellipsoid_settings_dialog(window) -> None:  # noqa: ANN001
    mol = window.view.molecule
    if mol is None or not window._is_crystal_molecule(mol):
        return
    values = {}
    resolver = getattr(window, "settings_resolver", None)
    if resolver is not None:
        try:
            values = resolver.resolve_section("crystal_overlay", mol)
        except Exception:
            values = {}
    dlg = QtWidgets.QDialog(window)
    dlg.setWindowTitle("原子変位楕円体の表示設定")
    layout = QtWidgets.QFormLayout(dlg)
    probability_combo = QtWidgets.QComboBox(dlg)
    probability_combo.setObjectName("crystal_ellipsoid_probability_combo")
    probability_combo.setEditable(True)
    probability_combo.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
    probability_combo.lineEdit().setValidator(QtGui.QIntValidator(10, 99, probability_combo))
    for value in (10, 30, 50, 70, 90, 95, 99):
        probability_combo.addItem(str(value), value)
    current_probability = int(values.get("crystal_overlay.ellipsoid_probability", window.view.crystal_ellipsoid_probability) or 50)
    idx = probability_combo.findData(current_probability)
    probability_combo.setCurrentIndex(idx if idx >= 0 else probability_combo.findData(50))
    probability_combo.setEditText(str(current_probability))
    layout.addRow("確率（10〜99%）", probability_combo)
    style_combo = QtWidgets.QComboBox(dlg)
    style_combo.setObjectName("crystal_ellipsoid_style_combo")
    for key, label in (
        ("solid", "ソリッド"),
        ("wireframe", "ワイヤーフレーム"),
        ("translucent", "半透明"),
        ("ortep", "ORTEP（クロス線）"),
    ):
        style_combo.addItem(label, key)
    current_style = str(values.get("crystal_overlay.ellipsoid_style", getattr(window.view, "crystal_ellipsoid_style", "solid")) or "solid")
    idx = style_combo.findData(current_style)
    style_combo.setCurrentIndex(idx if idx >= 0 else 0)
    layout.addRow("楕円体スタイル", style_combo)
    note = QtWidgets.QLabel("不正なADPはマゼンタの代替球、ADP欠損は任意径の球で表示します。", dlg)
    note.setWordWrap(True)
    layout.addRow(note)
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel, dlg)
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    layout.addRow(buttons)
    ok_button = buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
    probability_combo.editTextChanged.connect(lambda _text: ok_button.setEnabled(probability_combo.lineEdit().hasAcceptableInput()))
    if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
        return
    probability = int(probability_combo.currentText())
    style = str(style_combo.currentData() or "solid")
    setter = getattr(window, "_set_crystal_overlay_scoped_setting", None)
    if callable(setter):
        setter("crystal_overlay.ellipsoid_probability", probability)
        setter("crystal_overlay.ellipsoid_style", style)
    else:
        window.view.set_crystal_ellipsoid_probability(probability)
        style_setter = getattr(window.view, "set_crystal_ellipsoid_style", None)
        if callable(style_setter):
            style_setter(style)
    style_label = {
        "solid": "ソリッド",
        "wireframe": "ワイヤーフレーム",
        "translucent": "半透明",
        "ortep": "ORTEP（クロス線）",
    }.get(style, style)
    window.statusBar().showMessage(f"熱楕円体: {probability}% / {style_label} に設定しました", 3000)
