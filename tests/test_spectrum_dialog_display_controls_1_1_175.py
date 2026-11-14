from __future__ import annotations

from PySide6 import QtWidgets

from molecule_editor.core.gaussian.models import FrequencyMode, SpectrumPoint, TableColumn, TableData
from molecule_editor.gui.calculation_browser.spectrum_panel import SpectrumDialog, make_frequency_spectrum_dialog


def _app() -> QtWidgets.QApplication:
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _table() -> TableData:
    return TableData(
        title="Peaks",
        columns=(TableColumn("index", "Index"), TableColumn("x", "X")),
        rows=({"index": 1, "x": 100.0},),
    )


def test_spectrum_dialog_exposes_sticks_and_broadened_visibility_controls() -> None:
    _app()
    dialog = SpectrumDialog(
        "IR spectrum",
        "Frequency / cm^-1",
        "IR intensity",
        [SpectrumPoint(100.0, 1.0, 1)],
        [SpectrumPoint(98.0, 0.2, 1), SpectrumPoint(100.0, 1.0, 1)],
        _table(),
    )
    try:
        sticks_box = dialog.findChild(QtWidgets.QCheckBox, "spectrum_show_sticks_box")
        broad_box = dialog.findChild(QtWidgets.QCheckBox, "spectrum_show_broadened_box")
        assert sticks_box is not None
        assert broad_box is not None
        assert dialog.plot.show_sticks is True
        assert dialog.plot.show_broadened is True

        sticks_box.setChecked(False)
        assert dialog.plot.show_sticks is False
        assert dialog.plot.visible_series_count() == 1

        broad_box.setChecked(False)
        assert dialog.plot.show_broadened is False
        # Bounds still have a fallback so an empty display does not crash.
        assert dialog.plot._plotted_points() == dialog.plot.stick_points
    finally:
        dialog.close()


def test_frequency_spectrum_dialog_rebuilds_broadened_curve_when_parameters_change() -> None:
    _app()
    modes = [
        FrequencyMode(index=1, frequency_cm1=100.0, ir_intensity=1.0),
        FrequencyMode(index=2, frequency_cm1=150.0, ir_intensity=0.5),
    ]
    dialog = make_frequency_spectrum_dialog(modes, "ir")
    try:
        fwhm_spin = dialog.findChild(QtWidgets.QDoubleSpinBox, "spectrum_broadening_fwhm_spin")
        step_spin = dialog.findChild(QtWidgets.QDoubleSpinBox, "spectrum_broadening_step_spin")
        assert fwhm_spin is not None
        assert step_spin is not None
        assert fwhm_spin.value() == 12.0
        assert step_spin.value() == 2.0

        original = list(dialog._broadened)
        original_plot = list(dialog.plot.broadened_points)
        step_spin.setValue(5.0)
        assert dialog._broadened != original
        assert dialog.plot.broadened_points != original_plot
        assert dialog.plot.broadened_points == [(p.x, p.y) for p in dialog._broadened]
    finally:
        dialog.close()


def test_broadened_csv_uses_current_broadening_parameters() -> None:
    _app()
    modes = [FrequencyMode(index=1, frequency_cm1=100.0, ir_intensity=1.0)]
    dialog = make_frequency_spectrum_dialog(modes, "ir")
    try:
        step_spin = dialog.findChild(QtWidgets.QDoubleSpinBox, "spectrum_broadening_step_spin")
        assert step_spin is not None
        old_csv = dialog._broadened[1].x if len(dialog._broadened) > 1 else None
        step_spin.setValue(10.0)
        new_csv = dialog._broadened[1].x if len(dialog._broadened) > 1 else None
        assert old_csv != new_csv
    finally:
        dialog.close()
