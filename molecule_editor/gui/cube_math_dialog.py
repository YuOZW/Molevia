from __future__ import annotations

"""Interactive Cube arithmetic dialog backed by the VolumeCache workflow."""

from dataclasses import dataclass
from typing import Optional, Sequence

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.cube_math import CubeMathOperationPlan, CubeMathResult, execute_cube_math_plan
from molecule_editor.core.cube_math_workflow import (
    BINARY_CUBE_MATH_OPERATIONS,
    CUBE_MATH_OPERATION_LABELS,
    PreparedCubeMathResult,
    compatibility_for_entries,
    default_result_label,
    describe_volume_entry,
    execute_cube_math_entries,
)
from molecule_editor.core.models import CubeData
from molecule_editor.core.volume_cache import VolumeCacheEntry
from molecule_editor.gui.app_icon import apply_app_icon


@dataclass(frozen=True)
class CubeMathDialogResult:
    """Backward-compatible numerical result wrapper used by older callers."""

    result: CubeMathResult
    label: str
    warning: str = ""


class CubeMathDialogModel:
    OPERATIONS = tuple(CUBE_MATH_OPERATION_LABELS)

    def __init__(self, entries: Sequence[VolumeCacheEntry] = ()) -> None:
        self.entries = list(entries)

    def labels(self) -> list[str]:
        return [entry.key.as_text() for entry in self.entries]

    def execute(self, plan: CubeMathOperationPlan, left: CubeData, right: Optional[CubeData] = None) -> CubeMathDialogResult:
        """Execute the legacy CubeData-based model contract."""

        result = execute_cube_math_plan(plan, left, right)
        return CubeMathDialogResult(result=result, label=plan.describe())

    def execute_entries(
        self,
        plan: CubeMathOperationPlan,
        left: VolumeCacheEntry,
        right: Optional[VolumeCacheEntry] = None,
        *,
        result_label: str = "",
    ) -> PreparedCubeMathResult:
        return execute_cube_math_entries(plan, left, right, result_label=result_label)


class CubeMathDialog(QtWidgets.QDialog):
    """Choose cached volumes, execute arithmetic, and emit result actions.

    Cache registration, viewport display, and file saving are intentionally
    delegated to the MainWindow/controller via signals.
    """

    resultAddRequested = QtCore.Signal(object)
    resultDisplayRequested = QtCore.Signal(object)
    resultSaveRequested = QtCore.Signal(object)

    def __init__(self, model: Optional[CubeMathDialogModel] = None, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.model = model or CubeMathDialogModel()
        self._prepared_result: Optional[PreparedCubeMathResult] = None
        self._updating_label = False

        self.setWindowTitle("Cube演算")
        self.resize(760, 620)
        root = QtWidgets.QVBoxLayout(self)

        input_group = QtWidgets.QGroupBox("入力と演算")
        form = QtWidgets.QFormLayout(input_group)
        self.volume_a_combo = QtWidgets.QComboBox()
        self.volume_b_combo = QtWidgets.QComboBox()
        for entry in self.model.entries:
            label = entry.key.as_text()
            self.volume_a_combo.addItem(label, entry)
            self.volume_b_combo.addItem(label, entry)
        if self.volume_b_combo.count() > 1:
            self.volume_b_combo.setCurrentIndex(1)
        form.addRow("ボリューム A", self.volume_a_combo)
        form.addRow("ボリューム B", self.volume_b_combo)

        self.operation_combo = QtWidgets.QComboBox()
        for operation, label in CUBE_MATH_OPERATION_LABELS.items():
            self.operation_combo.addItem(label, operation)
        form.addRow("演算", self.operation_combo)

        self.scale_factor_spin = QtWidgets.QDoubleSpinBox()
        self.scale_factor_spin.setDecimals(8)
        self.scale_factor_spin.setRange(-1.0e9, 1.0e9)
        self.scale_factor_spin.setValue(1.0)
        form.addRow("定数倍係数", self.scale_factor_spin)

        self.normalize_target_spin = QtWidgets.QDoubleSpinBox()
        self.normalize_target_spin.setDecimals(8)
        self.normalize_target_spin.setRange(1.0e-12, 1.0e9)
        self.normalize_target_spin.setValue(1.0)
        form.addRow("正規化目標値", self.normalize_target_spin)

        clip_row = QtWidgets.QWidget()
        clip_layout = QtWidgets.QHBoxLayout(clip_row)
        clip_layout.setContentsMargins(0, 0, 0, 0)
        self.clip_min_spin = QtWidgets.QDoubleSpinBox()
        self.clip_max_spin = QtWidgets.QDoubleSpinBox()
        for spin in (self.clip_min_spin, self.clip_max_spin):
            spin.setDecimals(8)
            spin.setRange(-1.0e12, 1.0e12)
        self.clip_min_spin.setValue(-1.0)
        self.clip_max_spin.setValue(1.0)
        clip_layout.addWidget(QtWidgets.QLabel("最小"))
        clip_layout.addWidget(self.clip_min_spin, 1)
        clip_layout.addWidget(QtWidgets.QLabel("最大"))
        clip_layout.addWidget(self.clip_max_spin, 1)
        form.addRow("クリップ最小値 / クリップ最大値", clip_row)

        self.resample_checkbox = QtWidgets.QCheckBox("格子が異なる場合にBをAへ再サンプリング")
        self.resample_checkbox.setToolTip("二項演算ではVolume Aの格子を出力格子として使用します。")
        form.addRow("", self.resample_checkbox)

        self.result_label_edit = QtWidgets.QLineEdit()
        form.addRow("結果ラベル", self.result_label_edit)
        root.addWidget(input_group)

        compatibility_group = QtWidgets.QGroupBox("格子情報")
        compatibility_layout = QtWidgets.QVBoxLayout(compatibility_group)
        self.grid_info = QtWidgets.QPlainTextEdit()
        self.grid_info.setReadOnly(True)
        self.grid_info.setMaximumHeight(175)
        compatibility_layout.addWidget(self.grid_info)
        root.addWidget(compatibility_group)

        execute_row = QtWidgets.QHBoxLayout()
        self.execute_button = QtWidgets.QPushButton("演算を実行")
        self.execute_button.setDefault(True)
        self.execution_status = QtWidgets.QLabel("")
        self.execution_status.setWordWrap(True)
        execute_row.addWidget(self.execute_button)
        execute_row.addWidget(self.execution_status, 1)
        root.addLayout(execute_row)

        result_group = QtWidgets.QGroupBox("結果")
        result_form = QtWidgets.QFormLayout(result_group)
        self.result_name_value = QtWidgets.QLabel("—")
        self.result_range_value = QtWidgets.QLabel("—")
        self.result_memory_value = QtWidgets.QLabel("—")
        result_form.addRow("結果ラベル", self.result_name_value)
        result_form.addRow("スカラー範囲", self.result_range_value)
        result_form.addRow("推定メモリ", self.result_memory_value)
        root.addWidget(result_group)

        action_row = QtWidgets.QHBoxLayout()
        self.add_result_button = QtWidgets.QPushButton("結果をボリューム管理へ追加")
        self.display_result_button = QtWidgets.QPushButton("結果を表示")
        self.save_result_button = QtWidgets.QPushButton("Cubeとして保存")
        action_row.addWidget(self.add_result_button)
        action_row.addWidget(self.display_result_button)
        action_row.addWidget(self.save_result_button)
        action_row.addStretch(1)
        root.addLayout(action_row)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.volume_a_combo.currentIndexChanged.connect(self._on_inputs_changed)
        self.volume_b_combo.currentIndexChanged.connect(self._on_inputs_changed)
        self.operation_combo.currentIndexChanged.connect(self._on_operation_changed)
        self.scale_factor_spin.valueChanged.connect(self._on_inputs_changed)
        self.normalize_target_spin.valueChanged.connect(self._on_inputs_changed)
        self.clip_min_spin.valueChanged.connect(self._on_inputs_changed)
        self.clip_max_spin.valueChanged.connect(self._on_inputs_changed)
        self.resample_checkbox.toggled.connect(self._on_inputs_changed)
        self.result_label_edit.textChanged.connect(self._on_result_label_changed)
        self.execute_button.clicked.connect(self._execute)
        self.add_result_button.clicked.connect(lambda: self._emit_result(self.resultAddRequested))
        self.display_result_button.clicked.connect(lambda: self._emit_result(self.resultDisplayRequested))
        self.save_result_button.clicked.connect(lambda: self._emit_result(self.resultSaveRequested))

        self._on_operation_changed()

    def _operation(self) -> str:
        return str(self.operation_combo.currentData() or "add")

    @staticmethod
    def _entry(combo: QtWidgets.QComboBox) -> Optional[VolumeCacheEntry]:
        entry = combo.currentData()
        return entry if isinstance(entry, VolumeCacheEntry) else None

    def _set_parameter_visibility(self) -> None:
        op = self._operation()
        self.scale_factor_spin.setVisible(op == "scale")
        self.normalize_target_spin.setVisible(op == "normalize")
        clip_visible = op == "clip"
        self.clip_min_spin.parentWidget().setVisible(clip_visible)
        self.volume_b_combo.setEnabled(op in BINARY_CUBE_MATH_OPERATIONS)
        self.resample_checkbox.setEnabled(op in BINARY_CUBE_MATH_OPERATIONS)

    def _on_operation_changed(self, *_args) -> None:
        self._set_parameter_visibility()
        self._on_inputs_changed()

    def _on_result_label_changed(self, *_args) -> None:
        if self._updating_label:
            return
        self._invalidate_result()
        self._refresh_execute_state(update_label=False)

    def _on_inputs_changed(self, *_args) -> None:
        self._invalidate_result()
        self._refresh_execute_state(update_label=True)

    def _invalidate_result(self) -> None:
        self._prepared_result = None
        self.result_name_value.setText("—")
        self.result_range_value.setText("—")
        self.result_memory_value.setText("—")
        for button in (self.add_result_button, self.display_result_button, self.save_result_button):
            button.setEnabled(False)

    def _refresh_execute_state(self, *, update_label: bool) -> None:
        left = self._entry(self.volume_a_combo)
        right = self._entry(self.volume_b_combo)
        op = self._operation()
        binary = op in BINARY_CUBE_MATH_OPERATIONS
        can_execute = left is not None and (not binary or right is not None)
        status = ""
        lines: list[str] = []

        if left is not None:
            info = describe_volume_entry(left)
            lines.extend(self._format_volume_info("A", info))
        if binary and right is not None:
            info = describe_volume_entry(right)
            lines.extend(self._format_volume_info("B", info))
            report = compatibility_for_entries(left, right) if left is not None else None
            if report is not None:
                if report.compatible:
                    lines.append("互換性: 互換（再サンプリング不要）")
                else:
                    lines.append(f"互換性: 非互換 — {report.message}")
                    if self.resample_checkbox.isChecked():
                        lines.append("実行時にVolume BをVolume Aの格子へ再サンプリングします。")
                    else:
                        lines.append("再サンプリングを有効にしない限り実行できません。")
                        can_execute = False
                        status = "格子が互換ではありません。再サンプリングを有効にしてください。"
        elif not binary:
            lines.append("互換性: 単項演算のためVolume Bは使用しません。")

        if op == "clip" and self.clip_min_spin.value() > self.clip_max_spin.value():
            can_execute = False
            status = "クリップ最小値は最大値以下にしてください。"

        self.grid_info.setPlainText("\n".join(lines) if lines else "ボリューム／グリッド管理に利用可能な格子がありません。")
        self.execute_button.setEnabled(can_execute)
        self.execution_status.setText(status)

        if update_label and left is not None:
            plan = self._build_plan()
            suggested = default_result_label(plan, left, right if binary else None)
            self._updating_label = True
            try:
                self.result_label_edit.setText(suggested)
            finally:
                self._updating_label = False

    @staticmethod
    def _format_volume_info(prefix: str, info) -> list[str]:
        axes = " / ".join("(" + ", ".join(f"{v:.5g}" for v in axis) + ")" for axis in info.axes)
        return [
            f"ボリューム {prefix}: {info.key_text}",
            f"  寸法: {info.dimensions[0]} × {info.dimensions[1]} × {info.dimensions[2]}",
            f"  原点: ({info.origin[0]:.5g}, {info.origin[1]:.5g}, {info.origin[2]:.5g}) {info.units}",
            f"  axes: {axes}",
            f"  値の範囲: {info.scalar_range[0]:.6g} .. {info.scalar_range[1]:.6g}",
            f"  memory: {info.memory_message}",
        ]

    def _build_plan(self) -> CubeMathOperationPlan:
        left = self._entry(self.volume_a_combo)
        right = self._entry(self.volume_b_combo)
        return CubeMathOperationPlan(
            self._operation(),
            left_label=str(left.cube.label or "A") if left is not None else "A",
            right_label=str(right.cube.label or "B") if right is not None else "B",
            scale_factor=float(self.scale_factor_spin.value()),
            clip_min=float(self.clip_min_spin.value()),
            clip_max=float(self.clip_max_spin.value()),
            normalize_target_abs=float(self.normalize_target_spin.value()),
            resample=bool(self.resample_checkbox.isChecked()),
        )

    def _execute(self) -> None:
        left = self._entry(self.volume_a_combo)
        right = self._entry(self.volume_b_combo)
        if left is None:
            QtWidgets.QMessageBox.warning(self, "Cube演算", "ボリュームAを選択してください。")
            return
        if self._operation() in BINARY_CUBE_MATH_OPERATIONS and right is None:
            QtWidgets.QMessageBox.warning(self, "Cube演算", "ボリュームBを選択してください。")
            return
        try:
            prepared = self.model.execute_entries(
                self._build_plan(),
                left,
                right if self._operation() in BINARY_CUBE_MATH_OPERATIONS else None,
                result_label=self.result_label_edit.text(),
            )
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "Cube演算", f"演算を実行できませんでした。\n{exc}")
            return

        self._prepared_result = prepared
        lo, hi = prepared.cube.scalar_range
        self.result_name_value.setText(prepared.cube.label or prepared.result.label)
        self.result_range_value.setText(f"{lo:.8g} .. {hi:.8g}")
        self.result_memory_value.setText(prepared.memory_message)
        self.execution_status.setText("演算が完了しました。元のVolumeは変更されていません。")
        for button in (self.add_result_button, self.display_result_button, self.save_result_button):
            button.setEnabled(True)

    def _emit_result(self, signal) -> None:
        if self._prepared_result is None:
            QtWidgets.QMessageBox.information(self, "Cube演算", "先に演算を実行してください。")
            return
        signal.emit(self._prepared_result)
