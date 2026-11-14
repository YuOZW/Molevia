from __future__ import annotations

from PySide6 import QtWidgets

from molecule_editor.core.gaussian.models import SpectrumPoint, TableColumn, TableData
from molecule_editor.gui.calculation_browser.spectrum_panel import SpectrumDialog


def _app() -> QtWidgets.QApplication:
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_spectrum_dialog_no_sticks_broadened_tabs() -> None:
    _app()
    table = TableData(
        title="Peaks",
        columns=(TableColumn("index", "Index"), TableColumn("x", "X")),
        rows=({"index": 1, "x": 100.0},),
    )
    dialog = SpectrumDialog(
        "IR spectrum",
        "Frequency / cm^-1",
        "IR intensity",
        [SpectrumPoint(100.0, 1.0, 1)],
        [SpectrumPoint(99.0, 0.5, 1), SpectrumPoint(100.0, 1.0, 1)],
        table,
    )
    try:
        labels = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
        assert "Sticks" not in labels
        assert "Broadened" not in labels
        assert labels == ["スペクトル", "ピーク"]
    finally:
        dialog.close()
