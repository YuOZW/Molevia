from __future__ import annotations

from PySide6 import QtWidgets

from molecule_editor.core.gaussian.models import ExcitedState
from molecule_editor.gui.calculation_browser.spectrum_panel import make_td_spectrum_dialog
from molecule_editor.gui.plot_widgets import CombinedSpectrumPlotWidget


def _app() -> QtWidgets.QApplication:
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _states() -> list[ExcitedState]:
    return [
        ExcitedState(index=1, energy_ev=2.10, wavelength_nm=590.4, oscillator_strength=0.15),
        ExcitedState(index=2, energy_ev=3.25, wavelength_nm=381.5, oscillator_strength=0.60),
    ]


def test_td_spectrum_uses_single_combined_plot_and_keeps_states_table() -> None:
    _app()
    dialog = make_td_spectrum_dialog(_states())
    try:
        plots = dialog.findChildren(CombinedSpectrumPlotWidget)
        assert len(plots) == 1
        assert dialog.plot is plots[0]
        assert dialog.plot.stick_points == [(2.10, 0.15), (3.25, 0.60)]
        assert dialog.plot.visible_series_count() == 2

        labels = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
        assert labels == ["スペクトル", "ピーク"]
        assert "Sticks" not in labels
        assert "Broadened" not in labels

        table = dialog.findChild(QtWidgets.QTableWidget, "frequency_spectrum_table")
        assert table is not None
        assert table.rowCount() == 2
    finally:
        dialog.close()
