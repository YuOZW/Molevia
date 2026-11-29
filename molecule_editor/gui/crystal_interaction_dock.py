from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.contact_filters import ContactFilterOptions, filter_interactions, summarize_filtered_interactions
from molecule_editor.crystal.interaction_explorer import CrystalContactTableRow, build_crystal_contact_table_rows, contact_rows_to_highlight_plan, contact_table_rows_to_csv
from molecule_editor.crystal.motif_search import MotifSearchOptions, CrystalMotifRecord, search_crystal_motifs, motif_search_report
from molecule_editor.crystal.contact_presets import ContactPreset, builtin_contact_presets, contact_preset_by_id, build_contact_grow_plan, ContactGrowPlan
from molecule_editor.gui.crystal_contact_highlighter import ContactHighlightLayerState, ContactHighlightPlan, build_contact_highlight_plan


@dataclass
class CrystalInteractionDockState:
    visible: bool = False
    area: str = "right"
    width: int = 420
    selected_preset_id: str = "all_inter"
    show_labels: bool = True
    highlight_filtered: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "visible": bool(self.visible),
            "area": self.area,
            "width": int(self.width),
            "selected_preset_id": self.selected_preset_id,
            "show_labels": bool(self.show_labels),
            "highlight_filtered": bool(self.highlight_filtered),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "CrystalInteractionDockState":
        if not isinstance(data, Mapping):
            return cls()
        return cls(
            visible=bool(data.get("visible", False)),
            area=str(data.get("area", "right")),
            width=max(240, int(data.get("width", 420) or 420)),
            selected_preset_id=str(data.get("selected_preset_id", "all_inter")),
            show_labels=bool(data.get("show_labels", True)),
            highlight_filtered=bool(data.get("highlight_filtered", False)),
        )


@dataclass
class CrystalInteractionDockModel:
    mol: Molecule | None = None
    interactions: list[dict[str, Any]] = field(default_factory=list)
    options: ContactFilterOptions = field(default_factory=ContactFilterOptions)
    filtered: list[dict[str, Any]] = field(default_factory=list)
    table_rows: list[CrystalContactTableRow] = field(default_factory=list)
    motifs: list[CrystalMotifRecord] = field(default_factory=list)
    presets: list[ContactPreset] = field(default_factory=builtin_contact_presets)
    state: CrystalInteractionDockState = field(default_factory=CrystalInteractionDockState)
    last_grow_plan: ContactGrowPlan | None = None

    def set_data(self, mol: Molecule | None, interactions: Sequence[Mapping[str, Any]]) -> None:
        self.mol = mol
        self.interactions = [dict(item) for item in interactions]
        self.apply_filter(self.options)

    def apply_filter(self, options: ContactFilterOptions | None = None) -> list[dict[str, Any]]:
        self.options = options or ContactFilterOptions()
        self.filtered = filter_interactions(self.interactions, self.options, self.mol)
        self.table_rows = build_crystal_contact_table_rows(self.mol, self.filtered)
        return self.filtered

    def set_preset(self, preset_id: str) -> list[dict[str, Any]]:
        self.state.selected_preset_id = str(preset_id)
        preset = contact_preset_by_id(self.state.selected_preset_id)
        return self.apply_filter(preset.to_filter_options())

    def highlight_plan(self, rows: Sequence[int]) -> ContactHighlightPlan:
        selected_rows = list(rows)
        if self.state.highlight_filtered and not selected_rows:
            selected_rows = list(range(len(self.filtered)))
        if self.state.show_labels:
            return contact_rows_to_highlight_plan(self.mol, self.table_rows, selected_rows)
        return build_contact_highlight_plan(
            self.mol,
            self.filtered,
            selected_rows,
            layer_state=ContactHighlightLayerState(show_labels=False, show_filtered=self.state.highlight_filtered),
        )

    def csv(self) -> str:
        return contact_table_rows_to_csv(self.table_rows)

    def summary(self) -> dict[str, Any]:
        return summarize_filtered_interactions(self.filtered)

    def search_motifs(self, options: MotifSearchOptions | None = None) -> list[CrystalMotifRecord]:
        if self.mol is None:
            self.motifs = []
        else:
            self.motifs = search_crystal_motifs(self.mol, self.interactions, options or MotifSearchOptions())
        return self.motifs

    def grow_from_selected_atoms(self, seed_atoms: Sequence[int], *, generations: int = 2) -> ContactGrowPlan | None:
        if self.mol is None:
            self.last_grow_plan = None
        else:
            self.last_grow_plan = build_contact_grow_plan(
                self.mol,
                self.interactions,
                seed_atoms,
                preset=self.state.selected_preset_id,
                generations=int(generations),
            )
        return self.last_grow_plan

    def motif_report(self) -> str:
        return motif_search_report(self.motifs)


class CrystalInteractionDock(QtWidgets.QDockWidget):
    """Dockable Mercury-like contact explorer.

    The dock keeps analysis and filtering in CrystalInteractionDockModel so it is
    testable without a visible GUI.  MainWindow supplies two callbacks: one to
    select atoms and one to draw highlighted contact lines in the VTK view.
    """

    highlightRequested = QtCore.Signal(object)
    atomsActivated = QtCore.Signal(list)

    def __init__(
        self,
        parent=None,
        *,
        on_highlight: Callable[[ContactHighlightPlan], None] | None = None,
    ) -> None:
        super().__init__("相互作用エクスプローラ", parent)
        self.model = CrystalInteractionDockModel()
        self._on_highlight = on_highlight
        self._build_ui()

    def _build_ui(self) -> None:
        widget = QtWidgets.QWidget(self)
        self.setWidget(widget)
        layout = QtWidgets.QVBoxLayout(widget)
        filters = QtWidgets.QGridLayout()
        self.preset_combo = QtWidgets.QComboBox(widget)
        for preset in self.model.presets:
            self.preset_combo.addItem(preset.label, preset.preset_id)
        self.show_labels_check = QtWidgets.QCheckBox("ラベル", widget)
        self.show_labels_check.setChecked(True)
        self.highlight_filtered_check = QtWidgets.QCheckBox("絞り込み結果をすべて強調", widget)
        self.type_edit = QtWidgets.QLineEdit(widget)
        self.type_edit.setPlaceholderText("hbond, short_contact, halogen_bond, pi_pi, ch_pi")
        self.element_edit = QtWidgets.QLineEdit(widget)
        self.element_edit.setPlaceholderText("O,N,Cl ...")
        self.text_edit = QtWidgets.QLineEdit(widget)
        self.text_edit.setPlaceholderText("ラベル／対称操作を検索")
        self.max_distance = QtWidgets.QDoubleSpinBox(widget)
        self.max_distance.setRange(0.0, 30.0)
        self.max_distance.setDecimals(3)
        self.max_distance.setValue(8.0)
        self.intermolecular_combo = QtWidgets.QComboBox(widget)
        self.intermolecular_combo.addItem("全て", None)
        self.intermolecular_combo.addItem("分子間のみ", True)
        self.intermolecular_combo.addItem("分子内のみ", False)
        filters.addWidget(QtWidgets.QLabel("プリセット"), 0, 0)
        filters.addWidget(self.preset_combo, 0, 1)
        filters.addWidget(self.show_labels_check, 1, 0)
        filters.addWidget(self.highlight_filtered_check, 1, 1)
        filters.addWidget(QtWidgets.QLabel("種類"), 2, 0)
        filters.addWidget(self.type_edit, 2, 1)
        filters.addWidget(QtWidgets.QLabel("元素"), 3, 0)
        filters.addWidget(self.element_edit, 3, 1)
        filters.addWidget(QtWidgets.QLabel("最大距離 Å"), 4, 0)
        filters.addWidget(self.max_distance, 4, 1)
        filters.addWidget(self.intermolecular_combo, 5, 0, 1, 2)
        filters.addWidget(self.text_edit, 6, 0, 1, 2)
        layout.addLayout(filters)

        buttons = QtWidgets.QHBoxLayout()
        self.filter_button = QtWidgets.QPushButton("絞り込み", widget)
        self.highlight_button = QtWidgets.QPushButton("強調表示", widget)
        self.copy_button = QtWidgets.QPushButton("CSVをコピー", widget)
        self.motif_button = QtWidgets.QPushButton("モチーフ", widget)
        buttons.addWidget(self.filter_button)
        buttons.addWidget(self.highlight_button)
        buttons.addWidget(self.copy_button)
        buttons.addWidget(self.motif_button)
        layout.addLayout(buttons)

        self.summary_label = QtWidgets.QLabel(widget)
        layout.addWidget(self.summary_label)
        self.table = QtWidgets.QTableWidget(widget)
        self.table.setColumnCount(10)
        self.table.setHorizontalHeaderLabels(["#", "種類", "ラベル", "距離", "角度", "分子間", "原子", "対称操作", "出所", "状態"])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        self.detail = QtWidgets.QPlainTextEdit(widget)
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(120)
        layout.addWidget(self.detail)

        self.preset_combo.currentIndexChanged.connect(self.apply_preset_from_ui)
        self.show_labels_check.toggled.connect(self._update_highlight_state)
        self.highlight_filtered_check.toggled.connect(self._update_highlight_state)
        self.filter_button.clicked.connect(self.apply_filter_from_ui)
        self.highlight_button.clicked.connect(self.highlight_selected)
        self.copy_button.clicked.connect(lambda: QtGui.QGuiApplication.clipboard().setText(self.model.csv()))
        self.motif_button.clicked.connect(self.search_motifs)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.itemDoubleClicked.connect(lambda _item: self.highlight_selected())

    def set_interactions(self, mol: Molecule | None, interactions: Sequence[Mapping[str, Any]]) -> None:
        self.model.set_data(mol, interactions)
        self._populate_table()

    def _update_highlight_state(self) -> None:
        self.model.state.show_labels = bool(self.show_labels_check.isChecked())
        self.model.state.highlight_filtered = bool(self.highlight_filtered_check.isChecked())

    def apply_preset_from_ui(self) -> None:
        preset_id = str(self.preset_combo.currentData() or "all_inter")
        try:
            preset = contact_preset_by_id(preset_id)
        except Exception:
            return
        self.model.state.selected_preset_id = preset.preset_id
        if preset.interaction_types:
            self.type_edit.setText(",".join(preset.interaction_types))
        else:
            self.type_edit.clear()
        if preset.elements:
            self.element_edit.setText(",".join(preset.elements))
        if preset.max_distance is not None:
            self.max_distance.setValue(float(preset.max_distance))
        self.intermolecular_combo.setCurrentIndex(1 if preset.require_intermolecular is True else 2 if preset.require_intermolecular is False else 0)
        self.apply_filter_from_ui()

    def _options_from_ui(self) -> ContactFilterOptions:
        return ContactFilterOptions.from_strings(
            types=self.type_edit.text(),
            elements=self.element_edit.text(),
            max_distance=float(self.max_distance.value()) if self.max_distance.value() > 0 else None,
            require_intermolecular=self.intermolecular_combo.currentData(),
            text=self.text_edit.text().strip(),
        )

    def apply_filter_from_ui(self) -> None:
        self.model.apply_filter(self._options_from_ui())
        self._populate_table()

    def _populate_table(self) -> None:
        rows = self.model.table_rows
        self.table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            values = [
                str(row + 1),
                item.display_type,
                item.label,
                _fmt(item.distance),
                _fmt(item.angle),
                "yes" if item.intermolecular else "",
                item.atom_text,
                item.symmetry_code,
                item.source,
                item.status,
            ]
            for col, value in enumerate(values):
                cell = QtWidgets.QTableWidgetItem(value)
                cell.setToolTip(f"CIF報告値 {item.raw.get('reported_values', {})}\n座標再計算値 {item.raw.get('recalculated_values', {})}")
                self.table.setItem(row, col, cell)
        summary = self.model.summary()
        unresolved = (self.model.mol.metadata.get("crystal_unresolved_reported_contacts") or []) if self.model.mol else []
        self.summary_label.setText(f"{summary.get('count', 0)} contacts  {summary.get('counts_by_type', {})} / 未解決CIF報告 {len(unresolved)}")
        self.summary_label.setToolTip("\n".join(f"{item.get('label', '')} — {item.get('reason', '')}" for item in unresolved))
        self.table.resizeColumnsToContents()

    def selected_rows(self) -> list[int]:
        model = self.table.selectionModel()
        if model is None:
            return []
        return sorted({idx.row() for idx in model.selectedRows()})

    def highlight_selected(self) -> None:
        plan = self.model.highlight_plan(self.selected_rows())
        self.highlightRequested.emit(plan)
        if self._on_highlight is not None:
            self._on_highlight(plan)
        self.atomsActivated.emit(list(plan.selected_atom_indices))
        self.detail.setPlainText(plan.summary_text())

    def _selection_changed(self) -> None:
        rows = self.selected_rows()
        if not rows:
            return
        plan = self.model.highlight_plan(rows)
        self.highlightRequested.emit(plan)
        if self._on_highlight is not None:
            self._on_highlight(plan)
        self.atomsActivated.emit(list(plan.selected_atom_indices))
        self.detail.setPlainText(plan.summary_text())

    def search_motifs(self) -> None:
        motifs = self.model.search_motifs()
        self.detail.setPlainText(self.model.motif_report())
        if motifs:
            atoms = sorted({i for motif in motifs for i in motif.atom_indices})
            self.atomsActivated.emit(atoms)


def _fmt(value: Any) -> str:
    try:
        if value is None:
            return ""
        return f"{float(value):.3f}"
    except Exception:
        return ""
