from __future__ import annotations

from PySide6 import QtWidgets

from molecule_editor.core.gaussian.models import ExcitedState
from molecule_editor.gui.calculation_browser.spectrum_panel import make_td_spectrum_dialog


def _app() -> QtWidgets.QApplication:
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_td_spectrum_visibility_toggles_control_combined_plot() -> None:
    _app()
    dialog = make_td_spectrum_dialog([
        ExcitedState(index=1, energy_ev=2.0, oscillator_strength=0.4),
        ExcitedState(index=2, energy_ev=3.0, oscillator_strength=0.8),
    ])
    try:
        sticks_box = dialog.findChild(QtWidgets.QCheckBox, "spectrum_show_sticks_box")
        broad_box = dialog.findChild(QtWidgets.QCheckBox, "spectrum_show_broadened_box")
        assert sticks_box is not None
        assert broad_box is not None
        assert sticks_box.isChecked() is True
        assert broad_box.isChecked() is True

        sticks_box.setChecked(False)
        assert dialog.plot.show_sticks is False
        assert dialog.plot.show_broadened is True
        assert dialog.plot.visible_series_count() == 1

        broad_box.setChecked(False)
        assert dialog.plot.show_broadened is False
        assert dialog.plot.visible_series_count() == 0
        # Plot bounds still fall back to stored data so hiding both series is safe.
        assert dialog.plot._plotted_points() == dialog.plot.stick_points
    finally:
        dialog.close()
