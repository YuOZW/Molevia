from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PySide6 import QtCore, QtWidgets

from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.file_dialogs import get_save_file_name
from molecule_editor.gui.numeric_controls import NoWheelComboBox, NumericSpinSlider
from molecule_editor.config.constants import MO_MODE_LABELS, MO_MODES
from molecule_editor.core.models import Molecule
from molecule_editor.core.molecule_io import write_cube
from molecule_editor.core.orbital_display_defaults import (
    DEFAULT_ISOVALUE_BY_DATA_KIND as _DEFAULT_ISOVALUE_BY_DATA_KIND,
    quality_presets_for_data_kind,
)


class CollapsibleSection(QtWidgets.QWidget):
    """Small collapsible container for advanced settings."""

    def __init__(self, title: str, *, collapsed: bool = True, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.toggle_button = QtWidgets.QToolButton(self)
        self.toggle_button.setText(title)
        self.toggle_button.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.toggle_button.setArrowType(QtCore.Qt.RightArrow if collapsed else QtCore.Qt.DownArrow)
        self.toggle_button.setCheckable(True)
        self.toggle_button.setChecked(not collapsed)

        self.body = QtWidgets.QWidget(self)
        self.body_layout = QtWidgets.QFormLayout(self.body)
        self.body_layout.setContentsMargins(12, 4, 0, 0)
        self.body_layout.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self.body.setVisible(not collapsed)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.toggle_button)
        layout.addWidget(self.body)
        self.toggle_button.toggled.connect(self._set_expanded)

    def _set_expanded(self, expanded: bool) -> None:
        self.toggle_button.setArrowType(QtCore.Qt.DownArrow if expanded else QtCore.Qt.RightArrow)
        self.body.setVisible(bool(expanded))


class OrbitalAnalysisDialog(QtWidgets.QDialog):
    """Non-modal molecular orbital / orbital-level analysis window."""

    drawRequested = QtCore.Signal(dict, dict)

    def __init__(self, mol: Molecule, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.molecule = mol
        self.setWindowTitle("分子軌道解析")
        # The previous default width was 900 px.  Keep the same height but make
        # the tool window compact enough to keep the main VTK view visible.
        self.resize(540, 620)
        self.setMinimumWidth(500)
        self.setModal(False)
        self._active_spin = "alpha"
        self._syncing_selection = False
        self._operation_active = False
        self._settings_dirty_during_operation = False
        self._settings_ready = False
        self._syncing_isovalue = False
        self._last_data_kind = "molecular_orbital"
        self._isovalue_by_kind: Dict[str, float] = dict(_DEFAULT_ISOVALUE_BY_DATA_KIND)

        self.analysis = self._analysis_metadata(mol)
        self.orbitals: List[Dict[str, Any]] = list(self.analysis.get("orbitals") or [])
        self.alpha_orbitals, self.beta_orbitals = self._split_orbitals(self.orbitals)

        root = QtWidgets.QVBoxLayout(self)
        title = QtWidgets.QLabel(f"対象: {mol.name}")
        title.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        root.addWidget(title)

        meta = QtWidgets.QLabel(self._metadata_text())
        meta.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        meta.setWordWrap(True)
        root.addWidget(meta)

        note_text = str(self.analysis.get("preview_note") or "")
        if note_text:
            note = QtWidgets.QLabel(note_text)
            note.setWordWrap(True)
            root.addWidget(note)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        root.addWidget(splitter, 1)

        table_widget = QtWidgets.QWidget()
        table_layout = QtWidgets.QHBoxLayout(table_widget)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(10)
        self.alpha_group, self.alpha_table = self._create_orbital_table("αスピン")
        self.beta_group, self.beta_table = self._create_orbital_table("βスピン")
        table_layout.addWidget(self.alpha_group, 1)
        table_layout.addWidget(self.beta_group, 1)
        splitter.addWidget(table_widget)

        settings_widget = QtWidgets.QWidget()
        settings_layout = QtWidgets.QVBoxLayout(settings_widget)
        settings_layout.setContentsMargins(0, 0, 0, 0)
        settings_layout.setSpacing(6)

        basic_form = QtWidgets.QFormLayout()
        basic_form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        settings_layout.addLayout(basic_form)

        self.mode_combo = NoWheelComboBox()
        for mode in MO_MODES:
            self.mode_combo.addItem(MO_MODE_LABELS[mode], mode)
        basic_form.addRow("表示形式", self.mode_combo)

        self.data_kind_combo = NoWheelComboBox()
        self.data_kind_combo.addItem("分子軌道", "molecular_orbital")
        self.data_kind_combo.addItem("電子密度", "electron_density")
        self.data_kind_combo.addItem("スピン密度", "spin_density")
        if not self.orbitals:
            electron_density_index = self.data_kind_combo.findData("electron_density")
            if electron_density_index >= 0:
                self.data_kind_combo.setCurrentIndex(electron_density_index)
        basic_form.addRow("表示データ", self.data_kind_combo)

        self.iso_control = NumericSpinSlider(
            minimum=0.000001,
            maximum=0.200000,
            decimals=6,
            step=0.005,
            value=_DEFAULT_ISOVALUE_BY_DATA_KIND["molecular_orbital"],
        )
        basic_form.addRow("等値面", self.iso_control)

        self.opacity_control = NumericSpinSlider(
            minimum=5,
            maximum=100,
            decimals=0,
            step=5,
            value=65,
            integer=True,
            suffix=" %",
        )
        basic_form.addRow("透明度", self.opacity_control)

        self.quality_combo = NoWheelComboBox()
        for key in ("High", "Medium", "Low"):
            self.quality_combo.addItem(key, key)
        self.quality_combo.setCurrentText("Medium")
        self.quality_combo.currentIndexChanged.connect(self._apply_quality_preset)
        basic_form.addRow("品質プリセット", self.quality_combo)

        self.detail_section = CollapsibleSection("詳細設定", collapsed=True, parent=settings_widget)
        self.grid_spacing_control = NumericSpinSlider(
            minimum=0.10,
            maximum=2.00,
            decimals=2,
            step=0.05,
            value=0.35,
        )
        self.detail_section.body_layout.addRow("格子間隔 Å", self.grid_spacing_control)

        self.padding_control = NumericSpinSlider(
            minimum=0.5,
            maximum=10.0,
            decimals=1,
            step=0.5,
            value=3.0,
        )
        self.detail_section.body_layout.addRow("周囲余白 Å", self.padding_control)

        self.max_points_control = NumericSpinSlider(
            minimum=24,
            maximum=160,
            step=8,
            value=72,
            integer=True,
        )
        self.detail_section.body_layout.addRow("最大格子点/軸", self.max_points_control)
        settings_layout.addWidget(self.detail_section)

        settings_layout.addStretch(1)

        splitter.addWidget(settings_widget)
        splitter.setSizes([390, 210])

        self.current_orbital_label = QtWidgets.QLabel("表示中のデータ: なし")
        self.current_orbital_label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        root.addWidget(self.current_orbital_label)

        progress_layout = QtWidgets.QHBoxLayout()
        self.progress_label = QtWidgets.QLabel("待機中")
        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        progress_layout.addWidget(self.progress_label)
        progress_layout.addWidget(self.progress_bar, 1)
        root.addLayout(progress_layout)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        self.draw_button = QtWidgets.QPushButton("選択データを描画")
        self.save_cube_button = QtWidgets.QPushButton("Cubeファイルを保存...")
        buttons.addButton(self.draw_button, QtWidgets.QDialogButtonBox.ActionRole)
        buttons.addButton(self.save_cube_button, QtWidgets.QDialogButtonBox.ActionRole)
        root.addWidget(buttons)
        buttons.rejected.connect(self.reject)
        self.draw_button.clicked.connect(self._emit_draw_requested)
        self.save_cube_button.clicked.connect(self._save_selected_cube)
        self.iso_control.valueChanged.connect(self._on_isovalue_changed)
        self.data_kind_combo.currentIndexChanged.connect(self._on_data_kind_changed)
        self.mode_combo.currentIndexChanged.connect(self._mark_settings_dirty)
        self.quality_combo.currentIndexChanged.connect(self._mark_settings_dirty)
        self.opacity_control.valueChanged.connect(self._mark_settings_dirty)
        self.grid_spacing_control.valueChanged.connect(self._mark_settings_dirty)
        self.padding_control.valueChanged.connect(self._mark_settings_dirty)
        self.max_points_control.valueChanged.connect(self._mark_settings_dirty)
        self.alpha_table.itemSelectionChanged.connect(lambda: self._table_selection_changed("alpha"))
        self.beta_table.itemSelectionChanged.connect(lambda: self._table_selection_changed("beta"))
        self.alpha_table.itemDoubleClicked.connect(lambda _item: self._emit_draw_requested())
        self.beta_table.itemDoubleClicked.connect(lambda _item: self._emit_draw_requested())

        self._last_data_kind = self.selected_data_kind()
        self._set_isovalue_for_kind(self._last_data_kind)
        self._apply_quality_preset()
        self._populate_tables()
        self._sync_draw_button()
        self._settings_ready = True

    @staticmethod
    def _analysis_metadata(mol: Molecule) -> Dict[str, Any]:
        analysis = mol.metadata.get("orbital_analysis") or {}
        if getattr(analysis, "molevia_lazy_dict", False) and not getattr(analysis, "is_resolved", False):
            from molecule_editor.core.gaussian_lazy import resolve_gaussian_detail_payload

            analysis = resolve_gaussian_detail_payload(analysis, detail="orbital_analysis_dialog", section="orbital_analysis")
        if analysis:
            return dict(analysis)
        fchk = mol.metadata.get("fchk") or {}
        if fchk:
            return {
                "source": "fchk",
                "orbitals": list(fchk.get("orbitals") or []),
                "n_basis": fchk.get("n_basis", 0),
                "n_independent_functions": fchk.get("n_independent_functions", 0),
                "n_alpha_electrons": fchk.get("n_alpha_electrons", 0),
                "n_beta_electrons": fchk.get("n_beta_electrons", 0),
                "charge": fchk.get("charge", 0),
                "multiplicity": fchk.get("multiplicity", 1),
                "total_energy_hartree": fchk.get("total_energy_hartree"),
                "has_orbital_coefficients": True,
                "preview_note": fchk.get("preview_note") or "FCHKの基底関数・MO係数が揃っている場合は厳密GTOグリッド評価で描画します。不足時は軽量プレビューへfallbackします。",
            }
        return {}

    def _metadata_text(self) -> str:
        if not self.analysis:
            return "軌道準位情報: なし / 電子密度・スピン密度はGTO評価またはfallbackプレビューで生成可能"
        source = str(self.analysis.get("source_label") or self.analysis.get("source") or "unknown")
        energy = self.analysis.get("total_energy_hartree")
        energy_text = f", Energy={energy:.12f} Hartree" if isinstance(energy, (int, float)) else ""
        basis = self.analysis.get("n_basis")
        basis_text = f" / 基底関数: {basis}" if basis else ""
        return (
            f"ソース: {source}{basis_text} / "
            f"α電子: {self.analysis.get('n_alpha_electrons', 0)} / β電子: {self.analysis.get('n_beta_electrons', 0)} / "
            f"電荷: {self.analysis.get('charge', 0)} / 多重度: {self.analysis.get('multiplicity', 1)}{energy_text}"
        )

    def _create_orbital_table(self, title: str) -> Tuple[QtWidgets.QGroupBox, QtWidgets.QTableWidget]:
        container = QtWidgets.QGroupBox(title, self)
        layout = QtWidgets.QVBoxLayout(container)
        table = QtWidgets.QTableWidget(0, 3, container)
        table.setHorizontalHeaderLabels(["軌道準位", "占有数", "エネルギー / eV"])
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        table.setSortingEnabled(False)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        layout.addWidget(table)
        return container, table

    def _split_orbitals(self, orbitals: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        alpha: List[Dict[str, Any]] = []
        beta: List[Dict[str, Any]] = []
        restricted: List[Dict[str, Any]] = []
        for orbital in orbitals:
            spin = str(orbital.get("spin") or orbital.get("spin_label") or "").lower()
            if spin.startswith("alpha") or spin.startswith("α"):
                alpha.append(dict(orbital))
            elif spin.startswith("beta") or spin.startswith("β"):
                beta.append(dict(orbital))
            elif spin.startswith("restricted") or spin.startswith("制限") or not spin:
                restricted.append(dict(orbital))
            else:
                alpha.append(dict(orbital))
        if restricted:
            alpha.extend(self._spin_copies(restricted, "Alpha", "α"))
            beta.extend(self._spin_copies(restricted, "Beta", "β"))
        return self._sorted_by_no(alpha), self._sorted_by_no(beta)

    def _spin_copies(self, orbitals: Sequence[Dict[str, Any]], spin: str, label: str) -> List[Dict[str, Any]]:
        copies: List[Dict[str, Any]] = []
        for orbital in orbitals:
            copied = dict(orbital)
            copied["spin"] = spin
            copied["spin_label"] = label
            occ = copied.get("occupation")
            if isinstance(occ, (int, float)) and float(occ) > 1.0:
                copied["occupation"] = float(occ) / 2.0
            copies.append(copied)
        return copies

    @staticmethod
    def _sorted_by_no(orbitals: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        def key(orbital: Dict[str, Any]) -> Tuple[int, str]:
            try:
                no = int(orbital.get("index") or 0)
            except Exception:
                no = 0
            return no, str(orbital.get("rank") or "")
        return sorted((dict(o) for o in orbitals), key=key, reverse=True)

    @staticmethod
    def _display_rank(orbital: Dict[str, Any]) -> str:
        rank = str(orbital.get("rank") or f"MO {orbital.get('index', '')}").strip()
        for prefix in ("α-", "β-", "Alpha-", "Beta-"):
            if rank.startswith(prefix):
                return rank[len(prefix):]
        return rank

    def _populate_one_table(self, table: QtWidgets.QTableWidget, orbitals: Sequence[Dict[str, Any]]) -> None:
        table.setRowCount(len(orbitals))
        for row, orbital in enumerate(orbitals):
            values = [
                self._display_rank(orbital),
                float(orbital.get("occupation") or 0.0),
                float(orbital.get("energy_ev") or 0.0),
            ]
            for col, value in enumerate(values):
                if isinstance(value, float):
                    item = QtWidgets.QTableWidgetItem(f"{value:.6f}" if col == 2 else f"{value:.1f}")
                    item.setData(QtCore.Qt.DisplayRole, value)
                else:
                    item = QtWidgets.QTableWidgetItem(str(value))
                item.setData(QtCore.Qt.UserRole, dict(orbital))
                item.setData(QtCore.Qt.UserRole + 1, int(orbital.get("index") or 0))
                table.setItem(row, col, item)
        table.resizeColumnsToContents()

    def _populate_tables(self) -> None:
        self._populate_one_table(self.alpha_table, self.alpha_orbitals)
        self._populate_one_table(self.beta_table, self.beta_orbitals)
        alpha_row = self._preferred_initial_row(self.alpha_orbitals)
        beta_row = self._preferred_initial_row(self.beta_orbitals)
        if alpha_row >= 0:
            self.alpha_table.selectRow(alpha_row)
            self._active_spin = "alpha"
        elif beta_row >= 0:
            self.beta_table.selectRow(beta_row)
            self._active_spin = "beta"
        QtCore.QTimer.singleShot(0, lambda: self._scroll_to_homo_lumo(self.alpha_table, alpha_row))
        QtCore.QTimer.singleShot(0, lambda: self._scroll_to_homo_lumo(self.beta_table, beta_row))

    def _preferred_initial_row(self, orbitals: Sequence[Dict[str, Any]]) -> int:
        for i, orbital in enumerate(orbitals):
            rank = self._display_rank(orbital)
            if rank == "HOMO" or rank.endswith("HOMO"):
                return i
        for i, orbital in enumerate(orbitals):
            if float(orbital.get("occupation") or 0.0) <= 0.0:
                return max(0, i - 1)
        return 0 if orbitals else -1

    def _scroll_to_homo_lumo(self, table: QtWidgets.QTableWidget, row: int) -> None:
        if row < 0 or row >= table.rowCount():
            return
        item = table.item(row, 0)
        if item is not None:
            table.scrollToItem(item, QtWidgets.QAbstractItemView.PositionAtCenter)

    def _table_selection_changed(self, spin: str) -> None:
        if self._syncing_selection:
            return
        table = self.alpha_table if spin == "alpha" else self.beta_table
        if not table.selectionModel() or not table.selectionModel().selectedRows():
            self._sync_draw_button()
            return
        self._syncing_selection = True
        other = self.beta_table if spin == "alpha" else self.alpha_table
        other.clearSelection()
        self._syncing_selection = False
        self._active_spin = spin
        self._sync_draw_button()
        self._mark_settings_dirty()

    def _on_isovalue_changed(self, value: float) -> None:
        if self._syncing_isovalue:
            return
        kind = self.selected_data_kind()
        self._isovalue_by_kind[kind] = float(value)
        self._mark_settings_dirty()

    def _set_isovalue_for_kind(self, kind: str) -> None:
        self._syncing_isovalue = True
        try:
            self.iso_control.setValue(float(self._isovalue_by_kind.get(kind, _DEFAULT_ISOVALUE_BY_DATA_KIND.get(kind, 0.020000))))
            if kind == "electron_density":
                self.iso_control.setToolTip(
                    "電子密度の等値面値 (e/bohr^3)。厳密GTO密度の推奨初期値は 0.001 です。"
                    "GTO情報が不足したフォールバックプレビューは相対値で、定量値ではありません。"
                )
            elif kind == "spin_density":
                self.iso_control.setToolTip(
                    "スピン密度の等値面値。厳密GTO密度では e/bohr^3、フォールバックプレビューでは相対値です。"
                )
            else:
                self.iso_control.setToolTip("分子軌道振幅の表示等値面値です。")
        finally:
            self._syncing_isovalue = False

    def _on_data_kind_changed(self, *_args) -> None:
        previous = str(getattr(self, "_last_data_kind", "molecular_orbital") or "molecular_orbital")
        self._isovalue_by_kind[previous] = float(self.iso_control.value())
        current = self.selected_data_kind()
        self._last_data_kind = current
        self._set_isovalue_for_kind(current)
        self._apply_quality_preset()
        self._sync_draw_button()
        self._mark_settings_dirty()

    def selected_data_kind(self) -> str:
        return str(self.data_kind_combo.currentData() or "molecular_orbital")

    def current_target(self) -> Optional[Dict[str, Any]]:
        kind = self.selected_data_kind()
        if kind == "molecular_orbital":
            orbital = self.selected_orbital()
            if orbital is None:
                return None
            target = dict(orbital)
            target["data_kind"] = "molecular_orbital"
            return target
        return {"data_kind": kind, "kind": kind, "label": "電子密度" if kind == "electron_density" else "スピン密度"}

    def selected_orbital(self) -> Optional[Dict[str, Any]]:
        table = self.alpha_table if self._active_spin == "alpha" else self.beta_table
        indexes = table.selectionModel().selectedRows() if table.selectionModel() is not None else []
        if not indexes:
            other = self.beta_table if self._active_spin == "alpha" else self.alpha_table
            indexes = other.selectionModel().selectedRows() if other.selectionModel() is not None else []
            table = other
        if not indexes:
            return None
        item = table.item(indexes[0].row(), 0)
        data = item.data(QtCore.Qt.UserRole) if item is not None else None
        return dict(data) if isinstance(data, dict) else None

    def draw_settings(self) -> Dict[str, Any]:
        return {
            "data_kind": self.selected_data_kind(),
            "mode": self.mode_combo.currentData(),
            "quality": self.quality_combo.currentData(),
            "isovalue": float(self.iso_control.value()),
            "opacity": float(self.opacity_control.value()) / 100.0,
            "grid_spacing": float(self.grid_spacing_control.value()),
            "padding": float(self.padding_control.value()),
            "max_axis_points": int(round(self.max_points_control.value())),
        }

    def _apply_quality_preset(self, *_args) -> None:
        presets = quality_presets_for_data_kind(self.selected_data_kind())
        preset = presets.get(str(self.quality_combo.currentData() or "Medium"))
        if not preset:
            return
        self.grid_spacing_control.setValue(float(preset["grid_spacing"]))
        self.padding_control.setValue(float(preset["padding"]))
        self.max_points_control.setValue(float(preset["max_axis_points"]))

    def _sync_draw_button(self) -> None:
        target = self.current_target()
        kind = self.selected_data_kind()
        orbital_mode = kind == "molecular_orbital"
        self.alpha_group.setEnabled(orbital_mode)
        self.beta_group.setEnabled(orbital_mode)
        if orbital_mode:
            can_draw = bool(target and target.get("is_placeholder_drawable", False)) and not self._operation_active
        else:
            can_draw = self.molecule is not None and not self._operation_active
        self.draw_button.setEnabled(can_draw)
        self.save_cube_button.setEnabled(can_draw)
        if orbital_mode and target and not target.get("is_placeholder_drawable", False):
            tip = "このファイルには軌道係数がないため、軌道準位のみ表示できます。"
            self.draw_button.setToolTip(tip)
            self.save_cube_button.setToolTip(tip)
        elif orbital_mode and not target:
            tip = "描画する分子軌道を表から選択してください。"
            self.draw_button.setToolTip(tip)
            self.save_cube_button.setToolTip(tip)
        else:
            self.draw_button.setToolTip("")
            self.save_cube_button.setToolTip("")

    def _orbital_label_text(self, orbital: Optional[Dict[str, Any]]) -> str:
        if not orbital:
            return "なし"
        spin = str(orbital.get("spin_label") or orbital.get("spin") or "").strip()
        rank = self._display_rank(orbital)
        no = orbital.get("index")
        energy = orbital.get("energy_ev")
        suffix = f" / {float(energy):.4f} eV" if isinstance(energy, (int, float)) else ""
        no_text = f"No.{int(no)} " if isinstance(no, int) or str(no).isdigit() else ""
        spin_text = f"{spin} " if spin else ""
        return f"{spin_text}{no_text}{rank}{suffix}".strip()

    def _target_label_text(self, target: Optional[Dict[str, Any]]) -> str:
        if not target:
            return "なし"
        kind = str(target.get("data_kind") or target.get("kind") or "molecular_orbital")
        if kind == "electron_density":
            return "電子密度"
        if kind == "spin_density":
            return "スピン密度"
        return self._orbital_label_text(target)

    def _mark_settings_dirty(self, *_args) -> None:
        if not self._settings_ready:
            return
        if self._operation_active:
            self._settings_dirty_during_operation = True
            return
        self._set_operation_progress(0, "設定が変更されました")

    def _set_operation_progress(self, value: int, text: str) -> None:
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(max(0, min(100, int(value))))
        self.progress_label.setText(text)
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.ExcludeUserInputEvents)

    def _begin_operation(self, text: str, target: Dict[str, Any]) -> None:
        self._settings_dirty_during_operation = False
        self._operation_active = True
        self.current_orbital_label.setText(f"表示中のデータ: {self._target_label_text(target)}")
        self._sync_draw_button()
        self._set_operation_progress(5, text)

    def _finish_operation(self, text: str = "完了") -> None:
        self._set_operation_progress(100, text)
        self._operation_active = False
        self._sync_draw_button()
        if self._settings_dirty_during_operation:
            self._settings_dirty_during_operation = False
            self._set_operation_progress(0, "設定が変更されました")

    def _emit_draw_requested(self) -> None:
        target = self.current_target()
        if target is None or self._operation_active:
            return
        kind = str(target.get("data_kind") or target.get("kind") or "molecular_orbital")
        if kind == "molecular_orbital" and not target.get("is_placeholder_drawable", False):
            return
        self._begin_operation("データを生成中...", target)
        if kind == "molecular_orbital":
            self._set_operation_progress(20, "軌道フィールドを生成中...")
        else:
            self._set_operation_progress(20, f"{self._target_label_text(target)}フィールドを生成中...")
        try:
            self.drawRequested.emit(target, self.draw_settings())
        finally:
            self._finish_operation("描画完了")

    def _default_cube_filename(self, target: Dict[str, Any]) -> str:
        stem = Path(self.molecule.name or self.molecule.path or "molecule").stem
        kind = str(target.get("data_kind") or target.get("kind") or "molecular_orbital")
        if kind == "electron_density":
            suffix = "electron_density"
        elif kind == "spin_density":
            suffix = "spin_density"
        else:
            rank = self._display_rank(target).replace(" ", "_").replace("/", "-")
            spin = str(target.get("spin_label") or target.get("spin") or "").replace("α", "alpha").replace("β", "beta")
            no = target.get("index") or ""
            suffix = "_".join(p for p in (spin, f"MO{no}", rank) if p)
        return f"{stem}_{suffix}.cube"

    def _make_cube_for_target(self, target: Dict[str, Any]):  # noqa: ANN202
        kind = str(target.get("data_kind") or target.get("kind") or "molecular_orbital")
        grid_spacing = float(self.grid_spacing_control.value())
        padding = float(self.padding_control.value())
        max_axis_points = int(round(self.max_points_control.value()))
        if kind == "molecular_orbital":
            from molecule_editor.core.fchk import make_fchk_orbital_preview_cube

            return make_fchk_orbital_preview_cube(
                self.molecule,
                target,
                grid_spacing=grid_spacing,
                padding=padding,
                max_axis_points=max_axis_points,
            )
        if kind not in {"electron_density", "spin_density"}:
            raise ValueError(f"未対応の表示データです: {kind}")
        from molecule_editor.core.fchk import make_molecule_density_preview_cube

        return make_molecule_density_preview_cube(
            self.molecule,
            kind,
            grid_spacing=grid_spacing,
            padding=padding,
            max_axis_points=max_axis_points,
        )

    def _save_selected_cube(self) -> None:
        target = self.current_target()
        if target is None or self._operation_active:
            return
        kind = str(target.get("data_kind") or target.get("kind") or "molecular_orbital")
        if kind == "molecular_orbital" and not target.get("is_placeholder_drawable", False):
            return
        default_name = self._default_cube_filename(target)
        path, _ = get_save_file_name(
            self,
            title="Cubeファイルを保存",
            suggested_name=default_name,
            file_filter="Gaussian cube files (*.cube *.cub);;すべてのファイル (*.*)",
        )
        if not path:
            return
        if not Path(path).suffix:
            path += ".cube"
        self._begin_operation("Cubeファイルを生成中...", target)
        try:
            cube = self._make_cube_for_target(target)
            self._set_operation_progress(75, "Cubeファイルを書き出し中...")
            write_cube(
                path,
                self.molecule,
                cube,
                title=f"Moleviaプレビュー: {self._target_label_text(target)}",
                comment="Moleviaで生成。厳密な基底関数評価を利用できない場合、MO／密度生成にはプレビュー用の近似場を使用します。",
            )
        except Exception as exc:
            self._operation_active = False
            self._sync_draw_button()
            self._set_operation_progress(0, "保存失敗")
            QtWidgets.QMessageBox.critical(self, "Cube保存エラー", f"Cubeファイルの保存に失敗しました。\n\n{exc}")
            return
        self._finish_operation(f"保存完了: {Path(path).name}")
        QtWidgets.QMessageBox.information(self, "Cube保存", f"Cubeファイルを保存しました。\n\n{path}")
