from __future__ import annotations

from PySide6 import QtWidgets

from molecule_editor.core.gaussian.models import SpectrumPoint, TableColumn, TableData
from molecule_editor.gui.calculation_browser.spectrum_panel import SpectrumDialog
from molecule_editor.gui.plot_widgets import CombinedSpectrumPlotWidget


def _app() -> QtWidgets.QApplication:
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _table() -> TableData:
    return TableData(
        title="Peaks",
        columns=(TableColumn("index", "Index"), TableColumn("x", "X")),
        rows=({"index": 1, "x": 100.0},),
    )


def test_spectrum_dialog_uses_single_combined_plot() -> None:
    _app()
    dialog = SpectrumDialog(
        "IR spectrum",
        "Frequency / cm^-1",
        "IR intensity",
        [SpectrumPoint(100.0, 1.0, 1)],
        [SpectrumPoint(98.0, 0.2, 1), SpectrumPoint(100.0, 1.0, 1), SpectrumPoint(102.0, 0.2, 1)],
        _table(),
    )
    try:
        plots = dialog.findChildren(CombinedSpectrumPlotWidget)
        assert len(plots) == 1
        assert dialog.plot is plots[0]
        assert dialog.tabs.tabText(0) == "スペクトル"
        assert dialog.tabs.tabText(1) == "ピーク"
        assert dialog.findChild(QtWidgets.QTableWidget, "frequency_spectrum_table") is not None
    finally:
        dialog.close()
