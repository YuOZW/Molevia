from __future__ import annotations

from PySide6 import QtWidgets

from molecule_editor.gui.plot_widgets import CombinedSpectrumPlotWidget


def _app() -> QtWidgets.QApplication:
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_combined_spectrum_plot_overlays_sticks_and_broadened() -> None:
    _app()
    widget = CombinedSpectrumPlotWidget(
        sticks=[(100.0, 1.0), (200.0, 0.5)],
        broadened=[(90.0, 0.1), (100.0, 1.0), (110.0, 0.2)],
        title="IR spectrum",
        x_label="Frequency / cm^-1",
        y_label="IR intensity",
        stick_payloads=[1, 2],
    )
    try:
        assert widget.objectName() == "combined_spectrum_plot"
        assert widget.stick_points == [(100.0, 1.0), (200.0, 0.5)]
        assert widget.broadened_points == [(90.0, 0.1), (100.0, 1.0), (110.0, 0.2)]
        assert widget.visible_series_count() == 2
    finally:
        widget.close()


def test_combined_spectrum_selection_uses_stick_payloads() -> None:
    _app()
    widget = CombinedSpectrumPlotWidget(
        sticks=[(100.0, 1.0), (200.0, 0.5)],
        broadened=[(90.0, 0.1), (100.0, 1.0), (110.0, 0.2)],
        title="IR spectrum",
        x_label="Frequency / cm^-1",
        y_label="IR intensity",
        stick_payloads=[11, 22],
    )
    seen: list[object] = []
    widget.pointActivated.connect(seen.append)
    try:
        widget.select_index(1, emit_signal=True)
        assert seen == [22]
        assert widget.selected_index == 1
    finally:
        widget.close()


def test_combined_spectrum_bounds_include_broadened_curve() -> None:
    _app()
    widget = CombinedSpectrumPlotWidget(
        sticks=[(100.0, 1.0)],
        broadened=[(80.0, 0.1), (120.0, 0.1)],
        title="IR spectrum",
        x_label="Frequency / cm^-1",
        y_label="IR intensity",
        stick_payloads=[1],
    )
    try:
        xmin, xmax, _ymin, _ymax = widget._data_bounds()
        assert xmin <= 80.0
        assert xmax >= 120.0
        widget.set_show_broadened(False)
        xmin2, xmax2, _ymin2, _ymax2 = widget._data_bounds()
        assert xmin2 == 100.0
        assert xmax2 == 101.0
    finally:
        widget.close()
