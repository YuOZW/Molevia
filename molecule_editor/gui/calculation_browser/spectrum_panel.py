from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional, Sequence

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.gaussian.frequencies import broaden_frequency_spectrum, frequencies_table, frequency_stick_spectrum, spectrum_csv, write_spectrum_png
from molecule_editor.core.gaussian.models import ExcitedState, FrequencyMode, SpectrumPoint, TableData
from molecule_editor.core.gaussian.td import (
    absorption_stick_spectrum,
    broaden_absorption_spectrum,
    td_states_table,
    td_stick_spectrum_for_display,
    transform_td_spectrum_axis,
)
from molecule_editor.gui.calculation_browser.results_table import ResultsTableWidget
from molecule_editor.gui.file_dialogs import get_save_file_name


class SpectrumDialog(QtWidgets.QDialog):
    """Combined stick/broadened spectrum dialog with peak table."""

    def __init__(
        self,
        title: str,
        x_label: str,
        y_label: str,
        sticks: Sequence[SpectrumPoint],
        broadened: Sequence[SpectrumPoint],
        table: TableData,
        peak_callback: Optional[Callable[[int], None]] = None,
        scale_factor: float = 1.0,
        parent: Optional[QtWidgets.QWidget] = None,
        broadening_builder: Optional[Callable[[float, float], Sequence[SpectrumPoint]]] = None,
        broadening_fwhm: float = 12.0,
        broadening_step: float = 2.0,
        broadening_fwhm_label: str = "FWHM",
        broadening_step_label: str = "Step",
        x_axis_options: Optional[Sequence[tuple[str, str]]] = None,
        initial_x_axis: Optional[str] = None,
        x_axis_transformer: Optional[
            Callable[
                [str, Sequence[SpectrumPoint], Sequence[SpectrumPoint]],
                tuple[Sequence[SpectrumPoint], Sequence[SpectrumPoint], str],
            ]
        ] = None,
        x_axis_combo_object_name: str = "spectrum_x_axis_combo",
    ) -> None:
        super().__init__(parent)
        from molecule_editor.gui.app_icon import apply_app_icon
        from molecule_editor.gui.plot_widgets import CombinedSpectrumPlotWidget

        apply_app_icon(self)
        self.setWindowTitle(title)
        self._base_sticks = list(sticks)
        self._base_broadened = list(broadened)
        self._sticks = list(self._base_sticks)
        self._broadened = list(self._base_broadened)
        self._peak_callback = peak_callback
        self.scale_factor = float(scale_factor)
        self._broadening_builder = broadening_builder
        self._x_axis_transformer = x_axis_transformer
        self._x_label = x_label
        self._y_label = y_label
        layout = QtWidgets.QVBoxLayout(self)
        tabs = QtWidgets.QTabWidget()
        tabs.setObjectName("frequency_spectrum_tabs")

        self.plot = CombinedSpectrumPlotWidget(
            [(p.x, p.y) for p in self._sticks],
            [(p.x, p.y) for p in self._broadened],
            title,
            x_label,
            y_label,
            [p.source_index for p in self._sticks],
            self,
        )
        self.plot.pointActivated.connect(self._activate_peak_payload)
        tabs.addTab(self.plot, "スペクトル")
        table_widget = ResultsTableWidget(table, self)
        table_widget.setObjectName("frequency_spectrum_table")
        table_widget.itemDoubleClicked.connect(lambda item: self._activate_table_row(item.row(), table))
        tabs.addTab(table_widget, "ピーク")
        self.tabs = tabs
        layout.addWidget(tabs)

        controls = QtWidgets.QHBoxLayout()
        self.show_sticks_box = QtWidgets.QCheckBox("スティック")
        self.show_sticks_box.setObjectName("spectrum_show_sticks_box")
        self.show_sticks_box.setChecked(True)
        self.show_sticks_box.toggled.connect(self.plot.set_show_sticks)
        controls.addWidget(self.show_sticks_box)

        self.show_broadened_box = QtWidgets.QCheckBox("ブロードニング")
        self.show_broadened_box.setObjectName("spectrum_show_broadened_box")
        self.show_broadened_box.setChecked(True)
        self.show_broadened_box.toggled.connect(self.plot.set_show_broadened)
        controls.addWidget(self.show_broadened_box)

        self.x_axis_combo: Optional[QtWidgets.QComboBox] = None
        if x_axis_options and self._x_axis_transformer is not None:
            controls.addSpacing(12)
            controls.addWidget(QtWidgets.QLabel("X軸"))
            self.x_axis_combo = QtWidgets.QComboBox()
            self.x_axis_combo.setObjectName(x_axis_combo_object_name)
            for label, key in x_axis_options:
                self.x_axis_combo.addItem(str(label), str(key))
            if initial_x_axis is not None:
                index = self.x_axis_combo.findData(str(initial_x_axis))
                if index >= 0:
                    self.x_axis_combo.setCurrentIndex(index)
            self.x_axis_combo.currentIndexChanged.connect(self._apply_x_axis_selection)
            controls.addWidget(self.x_axis_combo)

        self.broadening_fwhm_spin: Optional[QtWidgets.QDoubleSpinBox] = None
        self.broadening_step_spin: Optional[QtWidgets.QDoubleSpinBox] = None
        if self._broadening_builder is not None:
            controls.addSpacing(12)
            self.broadening_fwhm_label = QtWidgets.QLabel(broadening_fwhm_label)
            self.broadening_fwhm_label.setObjectName("spectrum_broadening_fwhm_label")
            controls.addWidget(self.broadening_fwhm_label)
            self.broadening_fwhm_spin = QtWidgets.QDoubleSpinBox()
            self.broadening_fwhm_spin.setObjectName("spectrum_broadening_fwhm_spin")
            self.broadening_fwhm_spin.setDecimals(3)
            self.broadening_fwhm_spin.setRange(0.001, 5000.0)
            self.broadening_fwhm_spin.setSingleStep(1.0)
            self.broadening_fwhm_spin.setValue(float(broadening_fwhm))
            self.broadening_fwhm_spin.setToolTip("Gaussianブロードニングの半値全幅です。")
            self.broadening_fwhm_spin.valueChanged.connect(self._rebuild_broadened_curve)
            controls.addWidget(self.broadening_fwhm_spin)

            self.broadening_step_label = QtWidgets.QLabel(broadening_step_label)
            self.broadening_step_label.setObjectName("spectrum_broadening_step_label")
            controls.addWidget(self.broadening_step_label)
            self.broadening_step_spin = QtWidgets.QDoubleSpinBox()
            self.broadening_step_spin.setObjectName("spectrum_broadening_step_spin")
            self.broadening_step_spin.setDecimals(3)
            self.broadening_step_spin.setRange(0.001, 1000.0)
            self.broadening_step_spin.setSingleStep(0.5)
            self.broadening_step_spin.setValue(float(broadening_step))
            self.broadening_step_spin.setToolTip("ブロードニング曲線のサンプリング間隔です。")
            self.broadening_step_spin.valueChanged.connect(self._rebuild_broadened_curve)
            controls.addWidget(self.broadening_step_spin)

        controls.addSpacing(12)
        controls.addWidget(QtWidgets.QLabel("スケール係数"))
        self.scale_factor_spin = QtWidgets.QDoubleSpinBox()
        self.scale_factor_spin.setObjectName("frequency_scale_factor_spin")
        self.scale_factor_spin.setDecimals(4)
        self.scale_factor_spin.setRange(0.0001, 10.0)
        self.scale_factor_spin.setSingleStep(0.01)
        self.scale_factor_spin.setValue(float(scale_factor))
        self.scale_factor_spin.setToolTip("このスペクトル表示に適用する振動数スケール係数です。")
        controls.addWidget(self.scale_factor_spin)
        controls.addStretch(1)
        layout.addLayout(controls)

        buttons = QtWidgets.QHBoxLayout()
        copy_sticks = QtWidgets.QPushButton("スティックCSVをコピー")
        copy_sticks.setObjectName("spectrum_copy_sticks_csv_button")
        copy_sticks.clicked.connect(
            lambda: QtWidgets.QApplication.clipboard().setText(spectrum_csv(self._sticks, self._x_label, self._y_label))
        )
        copy_broad = QtWidgets.QPushButton("ブロードニングCSVをコピー")
        copy_broad.setObjectName("spectrum_copy_broadened_csv_button")
        copy_broad.clicked.connect(
            lambda: QtWidgets.QApplication.clipboard().setText(spectrum_csv(self._broadened, self._x_label, self._y_label))
        )
        export_png = QtWidgets.QPushButton("PNGとして書き出し...")
        export_png.setObjectName("frequency_spectrum_export_png_button")
        export_png.clicked.connect(lambda: self._export_png(title))
        close_button = QtWidgets.QPushButton("閉じる")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(copy_sticks)
        buttons.addWidget(copy_broad)
        buttons.addWidget(export_png)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)
        self.resize(820, 560)

    def _export_png(self, title: str) -> None:
        path, _selected = get_save_file_name(
            self,
            title="Export spectrum PNG",
            suggested_name="spectrum.png",
            file_filter="PNG image (*.png);;All files (*)",
        )
        if not path:
            return
        points = self._visible_export_points()
        write_spectrum_png(Path(path), points, title=title)

    def _visible_export_points(self) -> list[SpectrumPoint]:
        if self.show_broadened_box.isChecked() and self._broadened:
            return self._broadened
        if self.show_sticks_box.isChecked() and self._sticks:
            return self._sticks
        return self._broadened or self._sticks

    def _rebuild_broadened_curve(self) -> None:
        if self._broadening_builder is None or self.broadening_fwhm_spin is None or self.broadening_step_spin is None:
            return
        self._base_broadened = list(
            self._broadening_builder(float(self.broadening_fwhm_spin.value()), float(self.broadening_step_spin.value()))
        )
        if self.x_axis_combo is not None and self._x_axis_transformer is not None:
            self._apply_x_axis_selection()
            return
        self._broadened = list(self._base_broadened)
        self.plot.set_broadened_points([(p.x, p.y) for p in self._broadened])

    def set_spectrum_series(
        self,
        sticks: Sequence[SpectrumPoint],
        broadened: Sequence[SpectrumPoint],
        *,
        x_label: str,
    ) -> None:
        self._sticks = list(sticks)
        self._broadened = list(broadened)
        self._x_label = str(x_label)
        self.plot.set_spectrum_data(
            [(point.x, point.y) for point in self._sticks],
            [(point.x, point.y) for point in self._broadened],
            x_label=self._x_label,
            stick_payloads=[point.source_index for point in self._sticks],
        )

    def _apply_x_axis_selection(self, _index: int = -1) -> None:
        if self.x_axis_combo is None or self._x_axis_transformer is None:
            return
        axis_key = str(self.x_axis_combo.currentData() or "")
        sticks, broadened, x_label = self._x_axis_transformer(axis_key, self._base_sticks, self._base_broadened)
        self.set_spectrum_series(sticks, broadened, x_label=x_label)

    def _activate_peak_payload(self, payload: object) -> None:
        if self._peak_callback is None:
            return
        try:
            self._peak_callback(int(payload))
        except Exception:
            return

    def _activate_table_row(self, row: int, table: TableData) -> None:
        if self._peak_callback is None:
            return
        try:
            index = int(table.rows[row].get("index"))
        except Exception:
            return
        self._peak_callback(index)


def make_frequency_spectrum_dialog(
    modes: Sequence[FrequencyMode],
    kind: str,
    peak_callback: Optional[Callable[[int], None]] = None,
    parent: Optional[QtWidgets.QWidget] = None,
    scale_factor: float = 1.0,
) -> SpectrumDialog:
    is_raman = kind.lower().startswith("raman")
    title = "Raman spectrum" if is_raman else "IR spectrum"
    y_label = "Raman activity" if is_raman else "IR intensity / km mol^-1"
    sticks = frequency_stick_spectrum(modes, "raman" if is_raman else "ir", scale_factor=scale_factor)
    spectrum_kind = "raman" if is_raman else "ir"
    default_fwhm = 12.0
    default_step = 2.0
    broadened = broaden_frequency_spectrum(modes, spectrum_kind, fwhm_cm1=default_fwhm, step_cm1=default_step, scale_factor=scale_factor)
    return SpectrumDialog(
        title,
        "Frequency / cm^-1",
        y_label,
        sticks,
        broadened,
        frequencies_table(modes, scale_factor=scale_factor),
        peak_callback,
        scale_factor,
        parent,
        broadening_builder=lambda fwhm, step: broaden_frequency_spectrum(modes, spectrum_kind, fwhm_cm1=fwhm, step_cm1=step, scale_factor=scale_factor),
        broadening_fwhm=default_fwhm,
        broadening_step=default_step,
    )


def make_td_spectrum_dialog(
    states: Sequence[ExcitedState],
    peak_callback: Optional[Callable[[int], None]] = None,
    parent: Optional[QtWidgets.QWidget] = None,
    scale_factor: float = 1.0,
) -> SpectrumDialog:
    del scale_factor  # TD-DFT spectra use electronic transition energies directly.
    default_fwhm = 0.25
    default_step = 0.01
    sticks = absorption_stick_spectrum(states, "energy_ev")
    broadened = broaden_absorption_spectrum(states, "energy_ev", fwhm=default_fwhm, step=default_step)

    def transform_axis(
        axis_key: str,
        energy_sticks: Sequence[SpectrumPoint],
        energy_broadened: Sequence[SpectrumPoint],
    ) -> tuple[Sequence[SpectrumPoint], Sequence[SpectrumPoint], str]:
        if axis_key == "wavelength_nm":
            return (
                td_stick_spectrum_for_display(states, "wavelength_nm"),
                transform_td_spectrum_axis(energy_broadened, "wavelength_nm"),
                "Wavelength / nm",
            )
        return list(energy_sticks), list(energy_broadened), "Energy / eV"

    return SpectrumDialog(
        "TD-DFT absorption spectrum",
        "Energy / eV",
        "Oscillator strength",
        sticks,
        broadened,
        td_states_table(states),
        peak_callback,
        1.0,
        parent,
        broadening_builder=lambda fwhm, step: broaden_absorption_spectrum(states, "energy_ev", fwhm=fwhm, step=step),
        broadening_fwhm=default_fwhm,
        broadening_step=default_step,
        broadening_fwhm_label="FWHM / eV",
        broadening_step_label="Step / eV",
        x_axis_options=(("Energy (eV)", "energy_ev"), ("Wavelength (nm)", "wavelength_nm")),
        initial_x_axis="energy_ev",
        x_axis_transformer=transform_axis,
        x_axis_combo_object_name="td_spectrum_x_axis_combo",
    )
