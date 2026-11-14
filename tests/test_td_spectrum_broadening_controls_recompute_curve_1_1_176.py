from __future__ import annotations

from PySide6 import QtWidgets

from molecule_editor.core.gaussian.models import ExcitedState
from molecule_editor.gui.calculation_browser.spectrum_panel import make_td_spectrum_dialog


def _app() -> QtWidgets.QApplication:
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_td_spectrum_broadening_controls_recompute_curve() -> None:
    _app()
    dialog = make_td_spectrum_dialog([
        ExcitedState(index=1, energy_ev=2.0, oscillator_strength=0.4),
        ExcitedState(index=2, energy_ev=3.0, oscillator_strength=0.8),
    ])
    try:
        fwhm_label = dialog.findChild(QtWidgets.QLabel, "spectrum_broadening_fwhm_label")
        step_label = dialog.findChild(QtWidgets.QLabel, "spectrum_broadening_step_label")
        fwhm_spin = dialog.findChild(QtWidgets.QDoubleSpinBox, "spectrum_broadening_fwhm_spin")
        step_spin = dialog.findChild(QtWidgets.QDoubleSpinBox, "spectrum_broadening_step_spin")
        assert fwhm_label is not None
        assert step_label is not None
        assert fwhm_spin is not None
        assert step_spin is not None
        assert fwhm_label.text() == "FWHM / eV"
        assert step_label.text() == "Step / eV"
        assert fwhm_spin.value() == 0.25
        assert step_spin.value() == 0.01

        original = list(dialog._broadened)
        original_plot = list(dialog.plot.broadened_points)
        step_spin.setValue(0.05)
        assert dialog._broadened != original
        assert dialog.plot.broadened_points != original_plot
        assert dialog.plot.broadened_points == [(p.x, p.y) for p in dialog._broadened]
    finally:
        dialog.close()
