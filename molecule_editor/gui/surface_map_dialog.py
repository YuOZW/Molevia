from __future__ import annotations

"""Cube/ESP/表面解析ダイアログと軽量モデル。"""

from dataclasses import dataclass
from typing import Optional

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.esp_grid import EspGridOptions, evaluate_point_charge_esp_grid
from molecule_editor.core.models import CubeData, Molecule
from molecule_editor.core.orbital_grid import GridSpec
from molecule_editor.core.surface_map_workflow import EspGenerationRequest, SurfaceMapWorkflow
from molecule_editor.core.volume_cache import VolumeCache, VolumeCacheEntry
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.rendering.surface_colormap import SurfaceColorMapPlan, SurfaceColorMapSettings


@dataclass(frozen=True)
class SurfaceMapPreview:
    title: str
    message: str
    cube: Optional[CubeData] = None
    plan: Optional[SurfaceColorMapPlan] = None


class SurfaceMapDialogModel:
    """ダイアログから利用するQt非依存処理の薄いラッパー。"""

    def __init__(self, cache: Optional[VolumeCache] = None) -> None:
        self.workflow = SurfaceMapWorkflow(cache)

    @property
    def cache(self) -> VolumeCache:
        return self.workflow.cache

    def make_esp_preview(self, mol: Molecule, spec: Optional[GridSpec] = None, options: Optional[EspGridOptions] = None) -> SurfaceMapPreview:
        result = evaluate_point_charge_esp_grid(mol, spec=spec, options=options)
        cube = CubeData(path="", image=None, scalar_range=result.scalar_range, kind="esp", label="ESP推定", grid=result.grid)
        return SurfaceMapPreview(
            title="ESP推定",
            message=f"{result.note}; source={result.charge_source}; range={result.scalar_range[0]:.4g}..{result.scalar_range[1]:.4g}",
            cube=cube,
        )

    def make_colormap_plan(self, surface: CubeData, color: CubeData, settings: Optional[SurfaceColorMapSettings] = None, *, resample: bool = False) -> SurfaceMapPreview:
        from molecule_editor.core.volume_analysis import cube_to_volume_grid

        plan = SurfaceColorMapPlan.build(cube_to_volume_grid(surface), cube_to_volume_grid(color), settings=settings, resample=resample)
        return SurfaceMapPreview(title="表面カラーマップ", message="表面・色付けグリッドの計画を作成しました。", plan=plan)


class SurfaceMapDialog(QtWidgets.QDialog):
    surfaceDisplayRequested = QtCore.Signal(object)
    mappedSurfaceDisplayRequested = QtCore.Signal(object)
    espAddRequested = QtCore.Signal(object)

    def __init__(
        self,
        mol: Optional[Molecule] = None,
        parent: Optional[QtWidgets.QWidget] = None,
        *,
        cache: Optional[VolumeCache] = None,
    ) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.molecule = mol or Molecule(name="", path="", atoms=[])
        self.model = SurfaceMapDialogModel(cache)
        self.setWindowTitle("Cube/ESP/表面解析")
        self.resize(680, 620)
        self._build_ui()
        self.refresh_entries()
        self._refresh_charge_sources()

    def _build_ui(self) -> None:
        root = QtWidgets.QVBoxLayout(self)

        surface_group = QtWidgets.QGroupBox("表面表示／カラーマップ")
        form = QtWidgets.QFormLayout(surface_group)
        self.surface_source_combo = QtWidgets.QComboBox()
        self.surface_source_combo.currentIndexChanged.connect(self._surface_source_changed)
        form.addRow("表面データ:", self.surface_source_combo)

        self.color_source_combo = QtWidgets.QComboBox()
        self.color_source_combo.currentIndexChanged.connect(self._color_source_changed)
        form.addRow("色付けデータ:", self.color_source_combo)

        self.isovalue_spin = QtWidgets.QDoubleSpinBox()
        self.isovalue_spin.setDecimals(6)
        self.isovalue_spin.setRange(0.000001, 1.0e8)
        self.isovalue_spin.setSingleStep(0.001)
        form.addRow("等値面値:", self.isovalue_spin)

        self.opacity_spin = QtWidgets.QDoubleSpinBox()
        self.opacity_spin.setDecimals(2)
        self.opacity_spin.setRange(0.0, 1.0)
        self.opacity_spin.setSingleStep(0.05)
        self.opacity_spin.setValue(0.75)
        form.addRow("不透明度:", self.opacity_spin)

        lobe_row = QtWidgets.QWidget()
        lobe_layout = QtWidgets.QHBoxLayout(lobe_row)
        lobe_layout.setContentsMargins(0, 0, 0, 0)
        self.positive_box = QtWidgets.QCheckBox("正の表面")
        self.positive_box.setChecked(True)
        self.negative_box = QtWidgets.QCheckBox("負の表面")
        self.negative_box.setChecked(True)
        lobe_layout.addWidget(self.positive_box)
        lobe_layout.addWidget(self.negative_box)
        lobe_layout.addStretch(1)
        form.addRow("表面:", lobe_row)

        self.auto_color_range_box = QtWidgets.QCheckBox("自動（絶対値99パーセンタイルで0対称）")
        self.auto_color_range_box.setChecked(True)
        self.auto_color_range_box.toggled.connect(self._update_color_range_enabled)
        form.addRow("カラーレンジ:", self.auto_color_range_box)

        range_row = QtWidgets.QWidget()
        range_layout = QtWidgets.QHBoxLayout(range_row)
        range_layout.setContentsMargins(0, 0, 0, 0)
        self.color_min_spin = QtWidgets.QDoubleSpinBox()
        self.color_min_spin.setDecimals(6)
        self.color_min_spin.setRange(-1.0e9, 1.0e9)
        self.color_min_spin.setValue(-0.05)
        self.color_max_spin = QtWidgets.QDoubleSpinBox()
        self.color_max_spin.setDecimals(6)
        self.color_max_spin.setRange(-1.0e9, 1.0e9)
        self.color_max_spin.setValue(0.05)
        range_layout.addWidget(QtWidgets.QLabel("負"))
        range_layout.addWidget(self.color_min_spin)
        range_layout.addWidget(QtWidgets.QLabel("0"))
        range_layout.addWidget(self.color_max_spin)
        range_layout.addWidget(QtWidgets.QLabel("正"))
        form.addRow("手動範囲:", range_row)

        self.resample_box = QtWidgets.QCheckBox("格子が異なる場合、色付けデータを表面格子へ再サンプリングする")
        self.resample_box.setChecked(False)
        form.addRow("格子互換性:", self.resample_box)

        self.surface_info_label = QtWidgets.QLabel("")
        self.surface_info_label.setWordWrap(True)
        form.addRow("情報:", self.surface_info_label)

        action_row = QtWidgets.QWidget()
        action_layout = QtWidgets.QHBoxLayout(action_row)
        action_layout.setContentsMargins(0, 0, 0, 0)
        self.preview_button = QtWidgets.QPushButton("プレビュー")
        self.apply_button = QtWidgets.QPushButton("適用")
        self.preview_button.clicked.connect(lambda: self._emit_surface_request(commit=False))
        self.apply_button.clicked.connect(lambda: self._emit_surface_request(commit=True))
        action_layout.addWidget(self.preview_button)
        action_layout.addWidget(self.apply_button)
        action_layout.addStretch(1)
        form.addRow("", action_row)
        root.addWidget(surface_group)

        esp_group = QtWidgets.QGroupBox("ESPグリッド生成（点電荷推定）")
        esp_form = QtWidgets.QFormLayout(esp_group)
        notice = QtWidgets.QLabel("定量的なESP解析では、外部量子化学プログラムが生成したESP Cubeを優先してください。")
        notice.setWordWrap(True)
        esp_form.addRow(notice)
        self.esp_charge_source_combo = QtWidgets.QComboBox()
        esp_form.addRow("電荷:", self.esp_charge_source_combo)
        self.esp_quality_combo = QtWidgets.QComboBox()
        for label, value in (("高", "High"), ("中", "Medium"), ("低", "Low")):
            self.esp_quality_combo.addItem(label, value)
        self.esp_quality_combo.setCurrentIndex(1)
        esp_form.addRow("品質:", self.esp_quality_combo)
        self.add_esp_button = QtWidgets.QPushButton("ESPを生成してボリューム／グリッド管理へ追加")
        self.add_esp_button.clicked.connect(self._emit_esp_request)
        esp_form.addRow("", self.add_esp_button)
        root.addWidget(esp_group)

        self.status_label = QtWidgets.QLabel("")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)
        root.addStretch(1)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._update_color_range_enabled()

    @staticmethod
    def _entry_label(entry: VolumeCacheEntry) -> str:
        lo, hi = entry.scalar_range
        return f"{entry.key.label or entry.key.kind} [{entry.key.kind}]  {lo:.4g} .. {hi:.4g}"

    def refresh_entries(self) -> None:
        current_surface = self.surface_source_combo.currentData() if self.surface_source_combo.count() else None
        current_color = self.color_source_combo.currentData() if self.color_source_combo.count() else None
        entries = self.model.workflow.surface_entries()

        self.surface_source_combo.blockSignals(True)
        self.surface_source_combo.clear()
        for entry in entries:
            self.surface_source_combo.addItem(self._entry_label(entry), entry)
        self.surface_source_combo.blockSignals(False)

        self.color_source_combo.blockSignals(True)
        self.color_source_combo.clear()
        self.color_source_combo.addItem("色付けなし（単色／正負色）", None)
        preferred_esp = self.model.workflow.preferred_esp_entries()
        preferred_ids = {id(entry) for entry in preferred_esp}
        ordered = preferred_esp + [entry for entry in entries if id(entry) not in preferred_ids]
        for entry in ordered:
            self.color_source_combo.addItem(self._entry_label(entry), entry)
        self.color_source_combo.blockSignals(False)

        self._restore_combo_entry(self.surface_source_combo, current_surface)
        self._restore_combo_entry(self.color_source_combo, current_color)
        self._surface_source_changed()
        self._color_source_changed()

    @staticmethod
    def _restore_combo_entry(combo: QtWidgets.QComboBox, entry: object) -> None:
        if entry is None:
            return
        for index in range(combo.count()):
            if combo.itemData(index) is entry:
                combo.setCurrentIndex(index)
                return

    def _refresh_charge_sources(self) -> None:
        labels = {
            "auto": "自動（Mulliken/NPA/原子電荷を優先）",
            "mulliken": "Mulliken電荷",
            "npa": "NPA電荷",
            "atom_charge": "現在の原子電荷",
            "formal_charge": "形式電荷",
            "nuclear": "核電荷（簡易プレビュー）",
        }
        self.esp_charge_source_combo.clear()
        sources = self.model.workflow.available_charge_sources(self.molecule)
        for source in sources:
            self.esp_charge_source_combo.addItem(labels.get(source, source), source)

    def _surface_source_changed(self) -> None:
        entry = self.surface_source_combo.currentData()
        if not isinstance(entry, VolumeCacheEntry):
            self.surface_info_label.setText("ボリューム管理に利用可能なグリッドがありません。")
            self.preview_button.setEnabled(False)
            self.apply_button.setEnabled(False)
            return
        self.preview_button.setEnabled(True)
        self.apply_button.setEnabled(True)
        self.isovalue_spin.setValue(self.model.workflow.default_isovalue(entry.cube))
        kind = str(entry.cube.kind or "").lower()
        if kind in {"density", "electron_density", "esp"}:
            self.negative_box.setChecked(False)
        else:
            self.negative_box.setChecked(True)
        self.surface_info_label.setText(entry.summary())

    def _color_source_changed(self) -> None:
        mapped = isinstance(self.color_source_combo.currentData(), VolumeCacheEntry)
        self.auto_color_range_box.setEnabled(mapped)
        self.resample_box.setEnabled(mapped)
        self._update_color_range_enabled()

    def _update_color_range_enabled(self) -> None:
        mapped = isinstance(self.color_source_combo.currentData(), VolumeCacheEntry) if hasattr(self, "color_source_combo") else False
        manual = mapped and not self.auto_color_range_box.isChecked()
        self.color_min_spin.setEnabled(manual)
        self.color_max_spin.setEnabled(manual)

    def _emit_surface_request(self, *, commit: bool) -> None:
        surface_entry = self.surface_source_combo.currentData()
        if not isinstance(surface_entry, VolumeCacheEntry):
            return
        try:
            color_entry = self.color_source_combo.currentData()
            common = dict(
                isovalue=float(self.isovalue_spin.value()),
                opacity=float(self.opacity_spin.value()),
                show_positive=self.positive_box.isChecked(),
                show_negative=self.negative_box.isChecked(),
                commit=commit,
            )
            if isinstance(color_entry, VolumeCacheEntry):
                request = self.model.workflow.prepare_mapped_surface_request(
                    surface_entry,
                    color_entry,
                    resample=self.resample_box.isChecked(),
                    auto_range=self.auto_color_range_box.isChecked(),
                    manual_min=float(self.color_min_spin.value()),
                    manual_max=float(self.color_max_spin.value()),
                    **common,
                )
                self.mappedSurfaceDisplayRequested.emit(request)
                suffix = "（再サンプリングあり）" if request.resampled else ""
                self.status_label.setText(f"ESP/スカラー値で表面を色付けしました{suffix}。")
            else:
                request = self.model.workflow.prepare_surface_request(surface_entry, **common)
                self.surfaceDisplayRequested.emit(request)
                self.status_label.setText("表面を表示しました。")
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "Cube/ESP/表面解析", str(exc))

    def _emit_esp_request(self) -> None:
        source = self.esp_charge_source_combo.currentData() or "auto"
        quality = self.esp_quality_combo.currentData() or "Medium"
        self.espAddRequested.emit(EspGenerationRequest(quality=str(quality), charge_source=str(source)))
