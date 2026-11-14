from __future__ import annotations

import math

from PySide6 import QtWidgets

from molecule_editor.core.gaussian.models import ExcitedState, FrequencyMode
from molecule_editor.core.gaussian.td import HC_EV_NM
from molecule_editor.gui.calculation_browser.spectrum_panel import make_frequency_spectrum_dialog, make_td_spectrum_dialog


def _app() -> QtWidgets.QApplication:
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _states() -> list[ExcitedState]:
    return [
        ExcitedState(index=1, energy_ev=2.10, wavelength_nm=590.4, oscillator_strength=0.15),
        ExcitedState(index=2, energy_ev=3.25, wavelength_nm=None, oscillator_strength=0.60),
    ]


def test_td_spectrum_axis_combo_switches_all_display_series_and_preserves_payloads() -> None:
    _app()
    dialog = make_td_spectrum_dialog(_states())
    try:
        combo = dialog.findChild(QtWidgets.QComboBox, "td_spectrum_x_axis_combo")
        assert combo is not None
        assert combo.currentText() == "Energy (eV)"
        assert dialog._x_label == "Energy / eV"
        assert dialog.plot.x_label == "Energy / eV"
        assert dialog.plot.stick_points == [(2.10, 0.15), (3.25, 0.60)]
        assert dialog.plot.payloads == [1, 2]

        combo.setCurrentIndex(combo.findData("wavelength_nm"))
        assert combo.currentText() == "Wavelength (nm)"
        assert dialog._x_label == "Wavelength / nm"
        assert dialog.plot.x_label == "Wavelength / nm"
        assert dialog.plot.payloads == [1, 2]
        assert math.isclose(dialog.plot.stick_points[0][0], 590.4, rel_tol=1e-12)
        assert math.isclose(dialog.plot.stick_points[1][0], HC_EV_NM / 3.25, rel_tol=1e-12)
        assert [p.x for p in dialog._broadened] == sorted(p.x for p in dialog._broadened)

        fwhm_label = dialog.findChild(QtWidgets.QLabel, "spectrum_broadening_fwhm_label")
        step_label = dialog.findChild(QtWidgets.QLabel, "spectrum_broadening_step_label")
        assert fwhm_label is not None and fwhm_label.text() == "FWHM / eV"
        assert step_label is not None and step_label.text() == "Step / eV"

        step_spin = dialog.findChild(QtWidgets.QDoubleSpinBox, "spectrum_broadening_step_spin")
        assert step_spin is not None
        old_nm_curve = list(dialog._broadened)
        step_spin.setValue(0.05)
        assert dialog._broadened != old_nm_curve
        assert dialog._x_label == "Wavelength / nm"
        assert [p.x for p in dialog._broadened] == sorted(p.x for p in dialog._broadened)

        combo.setCurrentIndex(combo.findData("energy_ev"))
        assert dialog.plot.stick_points == [(2.10, 0.15), (3.25, 0.60)]
        assert dialog.plot.x_label == "Energy / eV"
    finally:
        dialog.close()


def test_ir_raman_dialogs_do_not_gain_td_axis_selector() -> None:
    _app()
    modes = [FrequencyMode(index=1, frequency_cm1=1000.0, ir_intensity=1.0, raman_activity=2.0)]
    for kind in ("ir", "raman"):
        dialog = make_frequency_spectrum_dialog(modes, kind)
        try:
            assert dialog.findChild(QtWidgets.QComboBox, "td_spectrum_x_axis_combo") is None
        finally:
            dialog.close()
