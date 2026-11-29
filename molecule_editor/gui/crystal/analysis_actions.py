"""CIF figure actions for versioned crystallographic analysis layers."""

import json

from PySide6 import QtCore, QtWidgets

from molecule_editor.crystal.analysis_layers import ANALYSIS_LAYERS_KEY, analysis_layers, validate_analysis_layers
from molecule_editor.gui.file_dialogs import get_open_file_name
from molecule_editor.gui.message_boxes import safe_warning


def _compute_analysis(molecule, operation, payload, options):
    if operation == "energy":
        from molecule_editor.crystal.energy_framework import read_energy_framework

        return read_energy_framework(payload["path"], molecule, payload.get("settings"), options=options)
    if operation in {"void", "void_mesh"}:
        from molecule_editor.crystal.void_channels import build_void_channels, void_component_mesh

        if operation == "void":
            layer = build_void_channels(molecule, payload.get("settings"), options=options)
        else:
            layer = {**payload["layer"], "settings": payload["settings"]}
        component = layer["settings"]["selected_component"]
        layer["mesh"] = void_component_mesh(layer, component, options=options)
        layer["mesh_component"] = component
        validate_analysis_layers([layer], molecule)
        return layer
    if operation == "coordination":
        from molecule_editor.crystal.coordination import build_coordination

        layer = build_coordination(molecule, payload["settings"], options=options)
        if "layer_id" in payload:
            layer.update(id=payload["layer_id"], revision=payload["revision"])
        return layer
    raise ValueError("未対応の結晶解析です。")


class _AnalysisBridge(QtCore.QObject):
    def __init__(self, window):
        super().__init__(window)
        from molecule_editor.gui.crystal_external_field_jobs import ExternalFieldController

        self.window = window
        self.controller = ExternalFieldController(self, compute=_compute_analysis,
                                                  is_current=lambda mol: window.view.molecule is mol,
                                                  selected_atoms=lambda: window.view.selected_atoms)
        self.progress = QtWidgets.QProgressDialog("結晶解析を実行しています。", "キャンセル", 0, 0, window)
        self.progress.setAutoClose(False)
        self.progress.hide()
        self.progress.canceled.connect(self.controller.cancel)
        self.controller.started.connect(self._started)
        self.controller.progressChanged.connect(self._progress)
        self.controller.resultReady.connect(self._finished)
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

    def _progress(self, _request_id, current, total, _phase):
        self.progress.setRange(0, min(2**31 - 1, total))
        self.progress.setValue(min(2**31 - 1, current))

    def _finished(self, result):
        if result.cancelled or result.stale:
            self.window.statusBar().showMessage("結晶解析の結果を取り消しました。", 5000)
        elif result.error:
            safe_warning(self.window, "結晶解析", result.error)
        elif result.layer is not None and self.controller.is_result_current(result):
            self.window._commit_crystal_analysis(result.molecule, result.layer)
            issues = result.layer.get("issues") or ()
            if issues:
                self.window.statusBar().showMessage(" / ".join(_issue_text(item) for item in issues[:3]), 10000)


def _issue_text(issue):
    return str(issue.get("message", issue)) if isinstance(issue, dict) else str(issue)


class _EnergyPairs(QtCore.QAbstractTableModel):
    headers = ("分子ペア", "エネルギー / kJ/mol", "状態")
    status = {
        "visible": "表示", "below_threshold": "閾値未満", "zero": "ゼロ", "missing": "値なし",
        "hidden": "非表示", "duplicate": "対称重複", "conflict": "値の不整合", "unresolved": "対応未解決",
    }

    def __init__(self, layer, parent):
        super().__init__(parent)
        self.layer = layer
        self.settings = layer["settings"]

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.layer["pairs"])

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=QtCore.Qt.DisplayRole):
        if orientation == QtCore.Qt.Horizontal and role == QtCore.Qt.DisplayRole:
            return self.headers[section]
        return super().headerData(section, orientation, role)

    def data(self, index, role=QtCore.Qt.DisplayRole):
        if not index.isValid():
            return None
        pair = self.layer["pairs"][index.row()]
        if role == QtCore.Qt.ToolTipRole:
            return "\n".join(pair["diagnostics"] or [str(pair["first"]), str(pair["second"])])
        if role != QtCore.Qt.DisplayRole:
            return None
        from molecule_editor.crystal.energy_framework import energy_pair_display

        display = energy_pair_display(pair, self.layer, self.settings)
        value = "—" if display["value"] is None else f'{display["value"]:.7g}'
        return (pair["id"], value, self.status.get(display["state"], display["state"]))[index.column()]

    def apply_settings(self, settings):
        self.settings = settings
        if self.rowCount():
            self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1))


def _energy_dialog(window, layer, issues):
    dialog = QtWidgets.QDialog(window)
    dialog.setWindowTitle("エネルギーフレームワーク")
    dialog.resize(680, 520)
    layout = QtWidgets.QVBoxLayout(dialog)
    form = QtWidgets.QFormLayout()
    component = QtWidgets.QComboBox(dialog)
    component.setObjectName("energy_component")
    component.addItems(layer["components"])
    component.setCurrentText(layer["settings"]["component"])
    form.addRow("成分", component)
    number_fields = {}
    for key, label, minimum, maximum in (("threshold", "表示閾値 / kJ/mol", 0, 1e6),
                                         ("radius_scale", "半径 / Å/(kJ/mol)", .000001, 100),
                                         ("opacity", "不透明度", 0, 1)):
        control = QtWidgets.QDoubleSpinBox(dialog)
        control.setObjectName(f"energy_{key}")
        control.setDecimals(6)
        control.setRange(minimum, maximum)
        control.setValue(layer["settings"][key])
        form.addRow(label, control)
        number_fields[key] = control
    visible = QtWidgets.QCheckBox("描画する", dialog)
    visible.setChecked(layer["settings"]["visible"])
    form.addRow(visible)
    layout.addLayout(form)
    summary = QtWidgets.QLabel(f'{layer["model"]} · {layer["software"]} {layer["software_version"]}\n'
                               "青 E<0、赤 E>0、金 選択。半径は尺度 × |E|。", dialog)
    summary.setWordWrap(True)
    layout.addWidget(summary)
    if issues:
        diagnostic = QtWidgets.QPlainTextEdit("\n".join(issues), dialog)
        diagnostic.setReadOnly(True)
        diagnostic.setMaximumHeight(100)
        layout.addWidget(diagnostic)
    table = QtWidgets.QTableView(dialog)
    table.setObjectName("energy_pairs")
    table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
    table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
    table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
    model = _EnergyPairs(layer, table)
    table.setModel(model)
    for index, pair in enumerate(layer["pairs"]):
        if pair["id"] == layer["settings"].get("selected_pair"):
            table.selectRow(index)
            break
    layout.addWidget(table)

    def options():
        rows = table.selectionModel().selectedRows()
        return {"component": component.currentText(), "visible": visible.isChecked(),
                **{key: entry.value() for key, entry in number_fields.items()},
                "selected_pair": layer["pairs"][rows[0].row()]["id"] if rows else None}

    component.currentIndexChanged.connect(lambda: model.apply_settings(options()))
    visible.toggled.connect(lambda: model.apply_settings(options()))
    number_fields["threshold"].valueChanged.connect(lambda: model.apply_settings(options()))
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    return options() if dialog.exec() == QtWidgets.QDialog.Accepted else None


def _void_options_dialog(window, selected_sites):
    dialog = QtWidgets.QDialog(window)
    dialog.setWindowTitle("周期セルの空隙・チャネルを計算")
    form = QtWidgets.QFormLayout(dialog)
    radius = QtWidgets.QDoubleSpinBox(dialog)
    radius.setObjectName("void_probe_radius")
    radius.setRange(0, 5)
    radius.setValue(1.2)
    form.addRow("プローブ半径 / Å", radius)
    grid = QtWidgets.QSpinBox(dialog)
    grid.setObjectName("void_grid_resolution")
    grid.setRange(8, 64)
    grid.setValue(24)
    form.addRow("各軸の格子点数", grid)
    policies = {}
    for key, label, choices in (
        ("occupancy", "占有率", (("正の占有率", "positive"), ("完全占有のみ", "full_only"))),
        ("hydrogen", "水素", (("CIFに従う", "as_cif"), ("除外する", "exclude"))),
        ("disorder", "disorder", (("秩序サイトのみ", "ordered_only"), ("選択した配座を採用", "explicit"))),
    ):
        combo = QtWidgets.QComboBox(dialog)
        combo.setObjectName(f"void_{key}")
        for text, value in choices:
            combo.addItem(text, value)
        form.addRow(label, combo)
        policies[key] = combo
    exclude = QtWidgets.QCheckBox(f"選択した {len(selected_sites)} サイトを解析から除外", dialog)
    exclude.setObjectName("void_exclude_selected")
    exclude.setEnabled(bool(selected_sites))
    form.addRow(exclude)
    form.addRow(QtWidgets.QLabel("非表示の原子も、採用条件を満たす場合は解析に含まれます。", dialog))
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec() != QtWidgets.QDialog.Accepted:
        return None
    settings = {"probe_radius": radius.value(), "grid_resolution": grid.value(),
                "excluded_site_indices": selected_sites if exclude.isChecked() else [],
                **{key: combo.currentData() for key, combo in policies.items()}}
    if settings["disorder"] == "explicit":
        crystal = window.view.molecule.metadata["crystal_structure"]
        settings["included_site_indices"] = sorted(set(selected_sites) | {
            index for index, site in enumerate(crystal.sites_asym) if not site.disorder_group
        })
    return settings


def _void_component_dialog(window, layer):
    from molecule_editor.crystal.analysis_layers import void_description

    dialog = QtWidgets.QDialog(window)
    dialog.setWindowTitle("空隙・チャネルの表示")
    form = QtWidgets.QFormLayout(dialog)
    summary = QtWidgets.QLabel(void_description(layer), dialog)
    summary.setWordWrap(True)
    form.addRow(summary)
    component = QtWidgets.QComboBox(dialog)
    component.setObjectName("void_component")
    component.addItem("全成分", None)
    for row in layer["components"]:
        component.addItem(f'{row["id"]} · {row["volume"]:.5g} Å³ ({row["fraction"]:.3%})'
                          f' · {row["dimension"]}次元 · {row["directions"]}', row["id"])
    component.setCurrentIndex(max(0, component.findData(layer["settings"]["selected_component"])))
    form.addRow("表示する成分", component)
    opacity = QtWidgets.QDoubleSpinBox(dialog)
    opacity.setRange(0, 1)
    opacity.setValue(layer["settings"]["opacity"])
    form.addRow("不透明度", opacity)
    visible = QtWidgets.QCheckBox("描画する", dialog)
    visible.setChecked(layer["settings"]["visible"])
    form.addRow(visible)
    if layer.get("issues"):
        info = QtWidgets.QPlainTextEdit("\n".join(_issue_text(item) for item in layer["issues"]), dialog)
        info.setReadOnly(True)
        form.addRow(info)
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec() != QtWidgets.QDialog.Accepted:
        return None
    return {**layer["settings"], "selected_component": component.currentData(), "opacity": opacity.value(),
            "visible": visible.isChecked()}


def _coordination_dialog(window, settings, existing=None, selected=()):
    from molecule_editor.crystal.analysis_layers import coordination_description

    dialog = QtWidgets.QDialog(window)
    dialog.setWindowTitle("配位多面体と周期網目")
    form = QtWidgets.QFormLayout(dialog)
    if existing:
        summary = QtWidgets.QLabel(coordination_description(existing), dialog)
        summary.setWordWrap(True)
        form.addRow(summary)
    reported = QtWidgets.QCheckBox("CIFの報告結合を採用", dialog)
    reported.setChecked(settings.get("include_reported", True))
    form.addRow(reported)
    cutoff = QtWidgets.QDoubleSpinBox(dialog)
    cutoff.setObjectName("coordination_cutoff")
    cutoff.setRange(0, 10)
    cutoff.setSpecialValueText("無効")
    cutoff.setValue(settings.get("geometric_cutoff") or 0)
    form.addRow("距離候補の上限 / Å", cutoff)
    network = QtWidgets.QCheckBox("網目を描画する", dialog)
    network.setObjectName("coordination_show_network")
    network.setChecked(settings.get("show_network", True))
    form.addRow(network)
    cells = QtWidgets.QSpinBox(dialog)
    cells.setObjectName("coordination_cells")
    cells.setRange(0, 2)
    cells.setValue(settings.get("expansion_cells", 0))
    form.addRow("網目の追加セル数（±各軸）", cells)
    opacity = QtWidgets.QDoubleSpinBox(dialog)
    opacity.setRange(0, 1)
    opacity.setValue(settings.get("opacity", .4))
    form.addRow("面の不透明度", opacity)
    visible = QtWidgets.QCheckBox("レイヤーを描画する", dialog)
    visible.setChecked(settings.get("visible", True))
    form.addRow(visible)
    checklist = QtWidgets.QListWidget(dialog)
    checklist.setObjectName("coordination_ligands")
    all_ligands = {}
    excluded = set(settings.get("excluded_ligand_ids", ()))
    if existing:
        for center in existing["centers"]:
            all_ligands.update((row["id"], row["evidence"]) for row in center["ligands"])
        for identifier in excluded:
            all_ligands.setdefault(identifier, ["除外済み"])
    crystal = window.view.molecule.metadata["crystal_structure"]
    for identifier, evidence in all_ligands.items():
        _, _, site, operation, shift = json.loads(identifier)
        item = QtWidgets.QListWidgetItem(f'{crystal.sites_asym[site].label} · 対称 {operation + 1} · {shift} · {", ".join(evidence)}')
        item.setData(QtCore.Qt.UserRole, identifier)
        item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
        item.setCheckState(QtCore.Qt.Unchecked if identifier in excluded else QtCore.Qt.Checked)
        checklist.addItem(item)
    if checklist.count():
        form.addRow("採用する配位子像", checklist)
    add_selected = QtWidgets.QCheckBox(f"3Dビューで選択した {len(selected)} 原子像を配位子に追加", dialog)
    if existing and selected:
        form.addRow(add_selected)
    if existing and existing.get("issues"):
        issues = QtWidgets.QPlainTextEdit("\n".join(_issue_text(item) for item in existing["issues"]), dialog)
        issues.setReadOnly(True)
        issues.setMaximumHeight(100)
        form.addRow(issues)
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec() != QtWidgets.QDialog.Accepted:
        return None
    changed = {**settings, "include_reported": reported.isChecked(), "geometric_cutoff": cutoff.value() or None,
               "show_network": network.isChecked(), "expansion_cells": cells.value(), "opacity": opacity.value(),
               "visible": visible.isChecked(), "excluded_ligand_ids": [
                   checklist.item(index).data(QtCore.Qt.UserRole) for index in range(checklist.count())
                   if checklist.item(index).checkState() == QtCore.Qt.Unchecked
               ]}
    if add_selected.isChecked():
        chosen = set(selected) - set(settings["center_ids"])
        changed["ligand_ids"] = sorted(set(changed.get("ligand_ids", ())) | chosen)
        changed["excluded_ligand_ids"] = sorted(set(changed["excluded_ligand_ids"]) - chosen)
    return changed


class CrystalAnalysisActionsMixin:
    def _crystal_analysis_controller(self):
        bridge = getattr(self, "_crystal_analysis_jobs", None)
        if bridge is None:
            bridge = _AnalysisBridge(self)
            self._crystal_analysis_jobs = bridge
        return bridge.controller

    def _commit_crystal_analysis(self, molecule, layer):
        layers = [row for row in analysis_layers(molecule) if row["id"] != layer["id"]]
        layers.append(layer)
        molecule.metadata[ANALYSIS_LAYERS_KEY] = layers
        molecule.modified = True
        self.view.refresh_scene(reset_camera=False)
        self._update_actions_enabled()

    def import_crystal_energy(self, path, settings=None):
        molecule = self.view.molecule
        if not self._is_crystal_molecule(molecule):
            raise ValueError("エネルギーを重ねる結晶を選択してください。")
        return self._crystal_analysis_controller().request(molecule, "energy", {"path": str(path), "settings": settings})

    def import_crystal_energy_dialog(self):
        if not self._is_crystal_molecule():
            return
        path, _ = get_open_file_name(self, title="エネルギーフレームワークを開く", file_filter="外部エネルギー (*.json)")
        if path:
            self.import_crystal_energy(path)

    def _choose_analysis_layer(self, kind):
        layers = analysis_layers(self.view.molecule, kind)
        if not layers:
            self.statusBar().showMessage("該当する結晶解析レイヤーがありません。", 5000)
            return None
        if len(layers) == 1:
            return layers[0]
        names = [f"{index + 1}  {row['name']}" for index, row in enumerate(layers)]
        name, accepted = QtWidgets.QInputDialog.getItem(self, "結晶解析", "レイヤー", names, editable=False)
        return layers[names.index(name)] if accepted else None

    def show_crystal_energy_dialog(self):
        layer = self._choose_analysis_layer("energy_framework")
        if layer is None:
            return
        molecule = self.view.molecule
        issues = [item["message"] for item in layer.get("issues", ())]
        issues.extend(item["message"] for item in molecule.metadata.get("crystal_scene_issues", ())
                      if item.get("layer_id") == layer["id"] and item["message"] not in issues)
        settings = _energy_dialog(self, layer, issues)
        if settings is not None and molecule is self.view.molecule:
            updated = {**layer, "settings": settings, "revision": layer.get("revision", 0) + 1}
            validate_analysis_layers([updated], molecule)
            self._commit_crystal_analysis(molecule, updated)

    def compute_crystal_void(self, settings=None):
        molecule = self.view.molecule
        if not self._is_crystal_molecule(molecule):
            raise ValueError("空隙を調べる結晶を選択してください。")
        return self._crystal_analysis_controller().request(molecule, "void", {"settings": settings})

    def compute_crystal_void_dialog(self):
        molecule = self.view.molecule
        if not self._is_crystal_molecule(molecule):
            return
        instances = molecule.metadata.get("crystal_instances") or ()
        sites = sorted({instances[index]["site_index"] for index in self.view.selected_atoms
                        if 0 <= index < len(instances) and instances[index].get("site_index") is not None})
        settings = _void_options_dialog(self, sites)
        if settings is not None and molecule is self.view.molecule:
            self.compute_crystal_void(settings)

    def show_crystal_void_dialog(self):
        layer = self._choose_analysis_layer("void_channel")
        if layer is None:
            return
        molecule = self.view.molecule
        settings = _void_component_dialog(self, layer)
        if settings is None or molecule is not self.view.molecule:
            return
        updated = {**layer, "revision": layer.get("revision", 0) + 1}
        if settings["selected_component"] != layer["settings"]["selected_component"]:
            updated.pop("mesh", None)
            updated.pop("mesh_component", None)
            self._crystal_analysis_controller().request(molecule, "void_mesh", {"layer": updated, "settings": settings})
        else:
            updated["settings"] = settings
            validate_analysis_layers([updated], molecule)
            self._commit_crystal_analysis(molecule, updated)

    def _selected_coordination_ids(self):
        from molecule_editor.crystal.figure_state import display_instance_ids

        ids = display_instance_ids(self.view.molecule)
        return [ids[index] for index in self.view.selected_atoms if 0 <= index < len(ids) and ids[index] is not None]

    def compute_crystal_coordination(self, settings, *, selection=None, previous=None):
        molecule = self.view.molecule
        if not self._is_crystal_molecule(molecule):
            raise ValueError("配位中心のある結晶を選択してください。")
        payload = {"settings": settings, "selection": selection}
        if previous is not None:
            payload.update(layer_id=previous["id"], revision=previous.get("revision", 0) + 1)
        return self._crystal_analysis_controller().request(molecule, "coordination", payload)

    def compute_crystal_coordination_dialog(self):
        molecule = self.view.molecule
        if not self._is_crystal_molecule(molecule):
            return
        selection = tuple(sorted(self.view.selected_atoms))
        identifiers = self._selected_coordination_ids()
        if not identifiers:
            self.statusBar().showMessage("最初に配位中心を選び、必要な配位子を追加してください。", 6000)
            return
        settings = _coordination_dialog(self, {"center_ids": identifiers[:1], "ligand_ids": identifiers[1:]})
        if settings is not None and molecule is self.view.molecule and selection == tuple(sorted(self.view.selected_atoms)):
            self.compute_crystal_coordination(settings, selection=selection)

    def show_crystal_coordination_dialog(self):
        layer = self._choose_analysis_layer("coordination")
        if layer is None:
            return
        molecule = self.view.molecule
        settings = _coordination_dialog(self, layer["settings"], existing=layer, selected=self._selected_coordination_ids())
        if settings is not None and molecule is self.view.molecule:
            self.compute_crystal_coordination(settings, previous=layer)
