from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.config.constants import (
    ADP_PROBABILITIES, ADP_STYLE_LABELS, ADP_STYLES, ATOM_LABEL_MODES, ATOM_LABEL_MODE_LABELS,
    BOND_ORDER_DISPLAY_MODES, BOND_ORDER_DISPLAY_MODE_LABELS, CAMERA_PROJECTION_MODES, CAMERA_PROJECTION_LABELS,
    COLOR_MODES, COLOR_MODE_LABELS, CRYSTAL_PERSISTENT_PACKING_MODES, CRYSTAL_VIEW_LABELS, DISPLAY_MODES, DISPLAY_MODE_LABELS,
    STYLE_MODES, STYLE_MODE_LABELS, VIEW_CAMERA_POLICY_MODES, VIEW_CAMERA_POLICY_LABELS, VTK_PREWARM_POLICIES, VTK_PREWARM_POLICY_LABELS,
)
from molecule_editor.core.preferences import (
    AdvancedPreferences, BuilderPreferences, CrystalDisplayPreferences, FileLoadingPreferences, GeneralPreferences, MoleviaPreferences,
    ProgramPathPreferences, RemoteDefaultPreferences, ShortcutPreferences, VisualOutputPreferences, VisualPreferences,
    VolumeDefaultPreferences,
)
from molecule_editor.core.preferences_runtime import resolve_program_command
from molecule_editor.core.shortcut_registry import default_shortcuts, effective_shortcuts, find_shortcut_conflicts
from molecule_editor.core.visual_presets import visual_preferences_for_preset
from molecule_editor.gui.file_dialogs import get_open_file_name
from molecule_editor.gui.preferences.page_base import PreferencesPage


def _combo(items, current):
    combo = QtWidgets.QComboBox()
    for label, data in items:
        combo.addItem(str(label), data)
    idx = combo.findData(current)
    if idx >= 0:
        combo.setCurrentIndex(idx)
    return combo


class GeneralPage(PreferencesPage):
    page_id, title, keywords = "general", "一般", ("起動", "workspace", "レイアウト", "復元")
    def __init__(self, value: GeneralPreferences, parent=None):
        super().__init__(parent); self._vtk_prewarm_policy = value.vtk_prewarm_policy
        self.remember_workspace = QtWidgets.QCheckBox("前回使用したワークスペースを復元する"); self.remember_workspace.setChecked(value.remember_workspace_mode)
        self.remember_layout = QtWidgets.QCheckBox("ウィンドウレイアウトを記憶する"); self.remember_layout.setChecked(value.remember_window_layout)
        self.form.insertRow(0, "ワークスペース", self.remember_workspace); self.form.insertRow(1, "ウィンドウ", self.remember_layout)
        for w in (self.remember_workspace, self.remember_layout): self._watch(w)
    def value(self): return GeneralPreferences(self._vtk_prewarm_policy, self.remember_workspace.isChecked(), self.remember_layout.isChecked())
    def reset_to_defaults(self):
        defaults=GeneralPreferences(); self._vtk_prewarm_policy=defaults.vtk_prewarm_policy; self.load(defaults); self.changed.emit()
    def load(self, v):
        self._vtk_prewarm_policy=v.vtk_prewarm_policy; self.remember_workspace.setChecked(v.remember_workspace_mode); self.remember_layout.setChecked(v.remember_window_layout)


class FilePage(PreferencesPage):
    page_id, title, keywords = "file_loading", "ファイル", ("Gaussian", "PDB", "SDF", "CIF", "結合", "disorder")
    def __init__(self, value: FileLoadingPreferences, parent=None):
        super().__init__(parent)
        self.intermediate=QtWidgets.QCheckBox("Gaussian等の中間構造も読み込む"); self.intermediate.setChecked(value.read_intermediate_geometries)
        self.weak=QtWidgets.QCheckBox("弱い結合も推定する"); self.weak.setChecked(value.infer_weak_bonds)
        self.pdb=QtWidgets.QCheckBox("PDBの残基情報を保持する"); self.pdb.setChecked(value.keep_pdb_residue_info)
        self.sdf=QtWidgets.QCheckBox("SDFのプロパティフィールドを保持する"); self.sdf.setChecked(value.keep_sdf_properties)
        self.disorder=_combo([("主要成分のみ", "major"), ("すべての成分", "all")], value.cif_disorder_mode)
        for row,(label,w) in enumerate((("Gaussian",self.intermediate),("結合",self.weak),("PDB",self.pdb),("SDF",self.sdf),("CIF disorder設定",self.disorder))): self.form.insertRow(row,label,w); self._watch(w)
    def value(self): return FileLoadingPreferences(self.intermediate.isChecked(),self.weak.isChecked(),self.pdb.isChecked(),self.sdf.isChecked(),str(self.disorder.currentData()))
    def reset_to_defaults(self): self.load(FileLoadingPreferences()); self.changed.emit()
    def load(self,v):
        self.intermediate.setChecked(v.read_intermediate_geometries); self.weak.setChecked(v.infer_weak_bonds); self.pdb.setChecked(v.keep_pdb_residue_info); self.sdf.setChecked(v.keep_sdf_properties); i=self.disorder.findData(v.cif_disorder_mode); self.disorder.setCurrentIndex(max(i,0))


class VisualPage(PreferencesPage):
    page_id, title, keywords = "visual", "表示・操作", ("モデル", "カラー", "スタイル", "カメラ", "回転", "ズーム", "ラベル")

    def __init__(self, value: VisualPreferences, parent=None):
        super().__init__(parent)
        self._source = value
        self.display=_combo([(DISPLAY_MODE_LABELS[v],v) for v in DISPLAY_MODES],value.display_mode)
        self.color=_combo([(COLOR_MODE_LABELS[v],v) for v in COLOR_MODES],value.color_mode)
        self.style=_combo([(STYLE_MODE_LABELS[v],v) for v in STYLE_MODES],value.style_mode)
        self.bond=_combo([(BOND_ORDER_DISPLAY_MODE_LABELS[v],v) for v in BOND_ORDER_DISPLAY_MODES],value.bond_order_display_mode)
        self.camera=_combo([(CAMERA_PROJECTION_LABELS[v],v) for v in CAMERA_PROJECTION_MODES],value.camera_projection_mode)
        self.outline=QtWidgets.QCheckBox("輪郭の強調を有効にする"); self.outline.setChecked(value.outline_emphasis_enabled)
        self.policy=_combo([(VIEW_CAMERA_POLICY_LABELS[v],v) for v in VIEW_CAMERA_POLICY_MODES],value.view_camera_policy)
        self.rotation=QtWidgets.QDoubleSpinBox(); self.rotation.setRange(.1,10); self.rotation.setDecimals(2); self.rotation.setValue(value.rotation_sensitivity)
        self.rotation_button=_combo([("右ドラッグ","right"),("左ドラッグ","left")], value.rotation_mouse_button)
        self.zoom=QtWidgets.QDoubleSpinBox(); self.zoom.setRange(1.005,2.0); self.zoom.setDecimals(3); self.zoom.setSingleStep(.005); self.zoom.setValue(value.wheel_zoom_factor)
        self.labels=_combo([(ATOM_LABEL_MODE_LABELS[v], v) for v in ATOM_LABEL_MODES],value.atom_label_mode)
        self.preset=_combo([("GaussView風","gaussview"),("Chemcraft風","chemcraft"),("Mercury風","mercury"),("論文図風","publication")],value.visual_preset)
        rows=(("起動時のモデル",self.display),("起動時のカラー",self.color),("起動時のスタイル",self.style),("結合スタイル",self.bond),("カメラ投影",self.camera),("輪郭の強調",self.outline),("ツリー切替時の視点",self.policy),("回転操作",self.rotation_button),("回転感度",self.rotation),("ズーム感度",self.zoom),("原子ラベル",self.labels),("表示プリセット",self.preset))
        for n,(label,w) in enumerate(rows): self.form.insertRow(n,label,w); self._watch(w)
        self.preset.currentIndexChanged.connect(self._on_preset_changed)

    def _on_preset_changed(self, _index=0):
        updated = visual_preferences_for_preset(self._source, str(self.preset.currentData()))
        blockers = [
            QtCore.QSignalBlocker(widget)
            for widget in (self.display, self.color, self.style, self.bond, self.labels, self.outline)
        ]
        try:
            for combo, data in (
                (self.display, updated.display_mode),
                (self.color, updated.color_mode),
                (self.style, updated.style_mode),
                (self.bond, updated.bond_order_display_mode),
                (self.labels, updated.atom_label_mode),
            ):
                idx = combo.findData(data)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
            self.outline.setChecked(updated.outline_emphasis_enabled)
        finally:
            del blockers

    def value(self):
        # Only fields represented on this page are replaced. Hidden persistent
        # fields (currently auto_bond_order_inference) survive Apply/OK/import.
        return replace(
            self._source,
            display_mode=str(self.display.currentData()),
            color_mode=str(self.color.currentData()),
            style_mode=str(self.style.currentData()),
            bond_order_display_mode=str(self.bond.currentData()),
            camera_projection_mode=str(self.camera.currentData()),
            outline_emphasis_enabled=self.outline.isChecked(),
            view_camera_policy=str(self.policy.currentData()),
            rotation_sensitivity=self.rotation.value(),
            rotation_mouse_button=str(self.rotation_button.currentData()),
            wheel_zoom_factor=self.zoom.value(),
            atom_label_mode=str(self.labels.currentData()),
            visual_preset=str(self.preset.currentData()),
        )

    def reset_to_defaults(self): self.load(VisualPreferences()); self.changed.emit()

    def load(self,v):
        self._source = v
        preset_blocker = QtCore.QSignalBlocker(self.preset)
        try:
            for combo,data in ((self.display,v.display_mode),(self.color,v.color_mode),(self.style,v.style_mode),(self.bond,v.bond_order_display_mode),(self.camera,v.camera_projection_mode),(self.policy,v.view_camera_policy),(self.rotation_button,v.rotation_mouse_button),(self.labels,v.atom_label_mode),(self.preset,v.visual_preset)):
                i=combo.findData(data); combo.setCurrentIndex(max(i,0))
        finally:
            del preset_blocker
        self.outline.setChecked(v.outline_emphasis_enabled); self.rotation.setValue(v.rotation_sensitivity); self.zoom.setValue(v.wheel_zoom_factor)


class BuilderPage(PreferencesPage):
    page_id, title, keywords = "builder", "構造ビルダー", ("template", "element", "Quick Clean", "UFF", "MMFF")
    def __init__(self,value:BuilderPreferences,parent=None):
        super().__init__(parent); self.template=QtWidgets.QLineEdit(value.template_path); self.element=QtWidgets.QLineEdit(value.element_config_path); self.clean=_combo([("内蔵のみ","builtin"),("RDKit UFF","uff"),("RDKit MMFF94","mmff")],value.quick_clean_refinement)
        for n,(label,w) in enumerate((("テンプレートパス",self.template),("元素設定JSON",self.element),("Quick Clean既定の精密化方式",self.clean))): self.form.insertRow(n,label,w); self._watch(w)
    def value(self): return BuilderPreferences(self.template.text().strip(),self.element.text().strip(),str(self.clean.currentData()))
    def reset_to_defaults(self): self.load(BuilderPreferences()); self.changed.emit()
    def load(self,v): self.template.setText(v.template_path); self.element.setText(v.element_config_path); i=self.clean.findData(v.quick_clean_refinement); self.clean.setCurrentIndex(max(i,0))


class ProgramPage(PreferencesPage):
    page_id, title, keywords = "program_paths", "計算プログラム", ("Gaussian","xTB","PSI4","LAMMPS")
    # formchk/cubegen commands belong to RemoteProfile post-processing.  Keep
    # their persisted values, but do not expose them as misleading local paths.
    _FIELDS=(("Gaussian","gaussian_command"),("xTB","xtb_command"),("PSI4","psi4_command"),("LAMMPS","lammps_command"))
    def __init__(self,value:ProgramPathPreferences,parent=None):
        super().__init__(parent); self._source=value; self.edits={}
        for row,(label,name) in enumerate(self._FIELDS):
            edit=QtWidgets.QLineEdit(getattr(value,name)); browse=QtWidgets.QPushButton("参照..."); check=QtWidgets.QPushButton("確認"); status=QtWidgets.QLabel("")
            box=QtWidgets.QWidget(); lay=QtWidgets.QHBoxLayout(box); lay.setContentsMargins(0,0,0,0); lay.addWidget(edit,1); lay.addWidget(browse); lay.addWidget(check); lay.addWidget(status)
            browse.clicked.connect(lambda _=False,e=edit,l=label:self._browse(e,l)); check.clicked.connect(lambda _=False,e=edit,s=status:self._check(e,s)); self._watch(edit); self.edits[name]=edit; self.form.insertRow(row,label,box)
    def _browse(self,edit,label):
        path,_=get_open_file_name(self,title=f"{label} 実行ファイル",file_filter="実行ファイル (*.*)",preferred_path=edit.text());
        if path: edit.setText(path)
    def _check(self,edit,status): status.setText("✓ 利用可能" if resolve_program_command(edit.text()) else "✗ 見つかりません")
    def value(self): return replace(self._source, **{name:self.edits[name].text().strip() for _,name in self._FIELDS})
    def reset_to_defaults(self): self.load(ProgramPathPreferences()); self.changed.emit()
    def load(self,v):
        self._source=v
        for _,name in self._FIELDS:self.edits[name].setText(getattr(v,name))


class RemotePage(PreferencesPage):
    page_id,title,keywords="remote_defaults","リモート／HPC",("scheduler","queue","walltime","cores","memory","profile")
    def __init__(self,v:RemoteDefaultPreferences,parent=None):
        super().__init__(parent); self.profile=QtWidgets.QLineEdit(v.profile_id); self.scheduler=_combo([("SLURM","slurm"),("PBS","pbs"),("なし","none")],v.scheduler); self.queue=QtWidgets.QLineEdit(v.queue); self.wall=QtWidgets.QLineEdit(v.walltime); self.cores=QtWidgets.QSpinBox(); self.cores.setRange(1,4096); self.cores.setValue(v.ncores); self.memory=QtWidgets.QLineEdit(v.memory)
        for n,(label,w) in enumerate((("既定profile",self.profile),("Scheduler",self.scheduler),("キュー／パーティション",self.queue),("Walltime",self.wall),("CPUコア数",self.cores),("Memory",self.memory))):self.form.insertRow(n,label,w);self._watch(w)
    def value(self): return RemoteDefaultPreferences(self.profile.text().strip(),str(self.scheduler.currentData()),self.queue.text().strip(),self.wall.text().strip(),self.cores.value(),self.memory.text().strip())
    def reset_to_defaults(self):self.load(RemoteDefaultPreferences());self.changed.emit()
    def load(self,v):self.profile.setText(v.profile_id);i=self.scheduler.findData(v.scheduler);self.scheduler.setCurrentIndex(max(i,0));self.queue.setText(v.queue);self.wall.setText(v.walltime);self.cores.setValue(v.ncores);self.memory.setText(v.memory)


class VolumePage(PreferencesPage):
    page_id,title,keywords="volume_defaults","MO・Volume",("grid","isovalue")
    def __init__(self,v:VolumeDefaultPreferences,parent=None):
        super().__init__(parent); self._source=v; self._memory_warning_mib=v.memory_warning_mib; self.spacing=QtWidgets.QDoubleSpinBox();self.spacing.setRange(.02,5);self.spacing.setDecimals(3);self.spacing.setValue(v.grid_spacing);self.iso=QtWidgets.QDoubleSpinBox();self.iso.setRange(.000001,1000000);self.iso.setDecimals(6);self.iso.setValue(v.isovalue)
        for n,(label,w) in enumerate((("グリッド間隔 / Å",self.spacing),("Isovalue",self.iso))):self.form.insertRow(n,label,w);self._watch(w)
    def value(self):return replace(self._source, grid_spacing=self.spacing.value(),isovalue=self.iso.value(),memory_warning_mib=self._memory_warning_mib)
    def reset_to_defaults(self):self.load(VolumeDefaultPreferences());self.changed.emit()
    def load(self,v):self._source=v;self._memory_warning_mib=v.memory_warning_mib;self.spacing.setValue(v.grid_spacing);self.iso.setValue(v.isovalue)


class CrystalPage(PreferencesPage):
    page_id,title,keywords="crystal_display","結晶",("packing","cell","ADP","XRD","void")

    def __init__(self,v:CrystalDisplayPreferences,parent=None):
        super().__init__(parent)
        self._source = v
        self.packing = _combo([(CRYSTAL_VIEW_LABELS[mode], mode) for mode in CRYSTAL_PERSISTENT_PACKING_MODES], v.default_packing_mode)
        self.cell=QtWidgets.QCheckBox("単位胞枠を表示");self.cell.setChecked(v.show_cell_frame)
        self.color=QtWidgets.QCheckBox("分子ごとに色分け");self.color.setChecked(v.color_by_molecule)
        self.adp = _combo([(f"{probability} %", probability) for probability in ADP_PROBABILITIES], v.adp_probability)
        self.adp_style=_combo([(ADP_STYLE_LABELS[style], style) for style in ADP_STYLES],v.adp_style)
        self.xrd=QtWidgets.QDoubleSpinBox();self.xrd.setRange(.01,20);self.xrd.setDecimals(5);self.xrd.setValue(v.xrd_wavelength)
        self.void=QtWidgets.QDoubleSpinBox();self.void.setRange(.01,20);self.void.setDecimals(2);self.void.setValue(v.void_probe_radius)
        for n,(label,w) in enumerate((("Packingモード",self.packing),("単位胞フレーム",self.cell),("分子カラー",self.color),("ADP確率",self.adp),("ADPスタイル",self.adp_style),("XRD波長 / Å",self.xrd),("空隙プローブ半径 / Å",self.void))):self.form.insertRow(n,label,w);self._watch(w)

    def value(self):
        # Interaction Dock fields are persistent but intentionally not exposed on
        # this page yet. Preserve them from the loaded snapshot.
        return replace(
            self._source,
            default_packing_mode=str(self.packing.currentData()),
            show_cell_frame=self.cell.isChecked(),
            color_by_molecule=self.color.isChecked(),
            adp_probability=int(self.adp.currentData()),
            adp_style=str(self.adp_style.currentData()),
            void_probe_radius=self.void.value(),
            xrd_wavelength=self.xrd.value(),
        )

    def reset_to_defaults(self):self.load(CrystalDisplayPreferences());self.changed.emit()

    def load(self,v):
        self._source = v
        for combo,data in ((self.packing,v.default_packing_mode),(self.adp,v.adp_probability),(self.adp_style,v.adp_style)):
            i=combo.findData(data); combo.setCurrentIndex(max(i,0))
        self.cell.setChecked(v.show_cell_frame);self.color.setChecked(v.color_by_molecule);self.xrd.setValue(v.xrd_wavelength);self.void.setValue(v.void_probe_radius)


class OutputPage(PreferencesPage):
    page_id,title,keywords="visual_output","出力",("画像","透明","rotation","frame","prefix")
    def __init__(self,v:VisualOutputPreferences,parent=None):
        super().__init__(parent); self._startup_visual_preset = v.startup_visual_preset; self.scale=QtWidgets.QSpinBox();self.scale.setRange(1,6);self.scale.setSuffix(" 倍");self.scale.setValue(v.image_scale);self.transparent=QtWidgets.QCheckBox("透明背景を既定にする");self.transparent.setChecked(v.transparent_background);self.frames=QtWidgets.QSpinBox();self.frames.setRange(2,720);self.frames.setValue(v.rotation_frame_count);self.prefix=QtWidgets.QLineEdit(v.rotation_prefix)
        for n,(label,w) in enumerate((("高品質画像倍率",self.scale),("PNG背景",self.transparent),("回転フレーム数",self.frames),("回転prefix",self.prefix))):self.form.insertRow(n,label,w);self._watch(w)
    def value(self):return VisualOutputPreferences(self._startup_visual_preset,self.scale.value(),self.transparent.isChecked(),self.frames.value(),self.prefix.text().strip() or "frame")
    def reset_to_defaults(self):self.load(VisualOutputPreferences());self.changed.emit()
    def load(self,v):self._startup_visual_preset=v.startup_visual_preset;self.scale.setValue(v.image_scale);self.transparent.setChecked(v.transparent_background);self.frames.setValue(v.rotation_frame_count);self.prefix.setText(v.rotation_prefix)


class AdvancedPage(PreferencesPage):
    page_id,title,keywords="advanced","詳細",("VTK","prewarm","memory","performance","診断","ウィンドウ状態")
    diagnosticsRequested = QtCore.Signal()
    resetUiStateRequested = QtCore.Signal()

    def __init__(self, context, parent=None):
        super().__init__(parent)
        general, volume, advanced = context
        self.prewarm = _combo([(VTK_PREWARM_POLICY_LABELS.get(v, v), v) for v in VTK_PREWARM_POLICIES], general.vtk_prewarm_policy)
        self.memory = QtWidgets.QSpinBox(); self.memory.setRange(64,1048576); self.memory.setSuffix(" MiB"); self.memory.setValue(volume.memory_warning_mib)
        self.diagnostics_button = QtWidgets.QPushButton("診断情報を開く...")
        self.reset_state_button = QtWidgets.QPushButton("保存されたウィンドウ状態をリセット")
        note = QtWidgets.QLabel("LOD、ワーカー数、描画デバウンス、キャッシュ閾値などの内部性能パラメータはMoleviaが自動管理します。")
        note.setWordWrap(True)
        self.form.insertRow(0,"VTK事前準備",self.prewarm); self.form.insertRow(1,"ボリュームメモリ警告",self.memory); self.form.insertRow(2,"サポート",self.diagnostics_button); self.form.insertRow(3,"UI状態",self.reset_state_button); self.form.insertRow(4,"性能設定",note)
        self._watch(self.prewarm); self._watch(self.memory)
        self.diagnostics_button.clicked.connect(self.diagnosticsRequested.emit); self.reset_state_button.clicked.connect(self.resetUiStateRequested.emit)

    def vtk_prewarm_policy(self): return str(self.prewarm.currentData())
    def memory_warning_mib(self): return int(self.memory.value())
    def value(self): return AdvancedPreferences(volume_memory_warning_mib=self.memory_warning_mib())
    def reset_to_defaults(self): self.load((GeneralPreferences(),VolumeDefaultPreferences(),AdvancedPreferences())); self.changed.emit()
    def load(self, context):
        general, volume, advanced = context
        i=self.prewarm.findData(general.vtk_prewarm_policy); self.prewarm.setCurrentIndex(max(i,0)); self.memory.setValue(volume.memory_warning_mib)


class ShortcutPage(PreferencesPage):
    page_id,title,keywords="shortcuts","ショートカット",("keyboard","key","shortcut")
    fixed_ids={"edit.undo","edit.redo"}
    def __init__(self,v:ShortcutPreferences,parent=None):
        super().__init__(parent);self._overrides=dict(v.overrides);self.search=QtWidgets.QLineEdit();self.search.setPlaceholderText("操作を検索");self.table=QtWidgets.QTableWidget(0,3);self.table.setHorizontalHeaderLabels(["操作","ショートカット","状態"]);self.table.horizontalHeader().setStretchLastSection(True);self.form.insertRow(0,"検索",self.search);self.form.insertRow(1,self.table);self.search.textChanged.connect(self._filter);self._populate()
    def _populate(self):
        defs=default_shortcuts();effective=effective_shortcuts(self._overrides);self.table.setRowCount(len(defs))
        for row,(aid,d) in enumerate(defs.items()):
            label=QtWidgets.QTableWidgetItem(d.label);label.setData(QtCore.Qt.ItemDataRole.UserRole,aid);self.table.setItem(row,0,label);edit=QtWidgets.QKeySequenceEdit(QtGui.QKeySequence(effective[aid]));edit.setEnabled(aid not in self.fixed_ids and d.editable);edit.keySequenceChanged.connect(lambda seq,a=aid,e=edit:self._changed(a,e,seq));self.table.setCellWidget(row,1,edit);state="固定" if aid in self.fixed_ids else ("変更済み" if aid in self._overrides else "既定");self.table.setItem(row,2,QtWidgets.QTableWidgetItem(state))
    def _changed(self,aid,edit,seq):
        value=seq.toString(QtGui.QKeySequence.SequenceFormat.PortableText);candidate=dict(self._overrides);candidate[aid]=value;conflicts=find_shortcut_conflicts(candidate)
        conflict=next((actions for actions in conflicts.values() if aid in actions),None)
        if conflict:
            other=next((a for a in conflict if a!=aid),"");answer=QtWidgets.QMessageBox.question(self,"ショートカットの競合",f"このショートカットは {other} に使用されています。既存割当を解除して置換しますか？")
            if answer!=QtWidgets.QMessageBox.StandardButton.Yes:
                edit.blockSignals(True);edit.setKeySequence(QtGui.QKeySequence(effective_shortcuts(self._overrides)[aid]));edit.blockSignals(False);return
            candidate[other]=""
        self._overrides=candidate;self.changed.emit();self._populate_preserve_filter()
    def _populate_preserve_filter(self):
        text=self.search.text();self.table.blockSignals(True);self._populate();self.table.blockSignals(False);self.search.setText(text);self._filter(text)
    def _filter(self,text):
        q=str(text).strip().lower()
        for row in range(self.table.rowCount()):
            label=self.table.item(row,0);aid=str(label.data(QtCore.Qt.ItemDataRole.UserRole));d=default_shortcuts()[aid];self.table.setRowHidden(row,bool(q and q not in f"{d.label} {aid} {d.default_sequence}".lower()))
    def value(self):return ShortcutPreferences(dict(self._overrides))
    def reset_to_defaults(self):self._overrides={};self._populate();self.changed.emit()
    def load(self,v):self._overrides=dict(v.overrides);self._populate()
