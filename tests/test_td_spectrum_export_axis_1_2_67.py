from __future__ import annotations

from pathlib import Path

from PySide6 import QtWidgets

from molecule_editor.core.gaussian.models import ExcitedState
from molecule_editor.gui.calculation_browser import spectrum_panel
from molecule_editor.gui.calculation_browser.spectrum_panel import make_td_spectrum_dialog


def _app() -> QtWidgets.QApplication:
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _states() -> list[ExcitedState]:
    return [ExcitedState(index=1, energy_ev=2.0, wavelength_nm=620.0, oscillator_strength=0.25)]


def test_td_csv_buttons_follow_current_axis() -> None:
    app = _app()
    dialog = make_td_spectrum_dialog(_states())
    try:
        combo = dialog.findChild(QtWidgets.QComboBox, "td_spectrum_x_axis_combo")
        sticks_button = dialog.findChild(QtWidgets.QPushButton, "spectrum_copy_sticks_csv_button")
        broadened_button = dialog.findChild(QtWidgets.QPushButton, "spectrum_copy_broadened_csv_button")
        assert combo is not None and sticks_button is not None and broadened_button is not None

        sticks_button.click()
        assert app.clipboard().text().splitlines()[0].startswith("Energy / eV,")

        combo.setCurrentIndex(combo.findData("wavelength_nm"))
        sticks_button.click()
        assert app.clipboard().text().splitlines()[0].startswith("Wavelength / nm,")
        assert "620.00000000" in app.clipboard().text()
        broadened_button.click()
        assert app.clipboard().text().splitlines()[0].startswith("Wavelength / nm,")
    finally:
        dialog.close()


def test_td_png_export_uses_current_display_axis_points(monkeypatch, tmp_path: Path) -> None:
    _app()
    dialog = make_td_spectrum_dialog(_states())
    captured: dict[str, object] = {}

    def fake_dialog(*_args, **_kwargs):
        return str(tmp_path / "spectrum.png"), "PNG image (*.png)"

    def fake_write(path, points, *, title="Spectrum", **_kwargs):
        captured["path"] = Path(path)
        captured["points"] = list(points)
        captured["title"] = title
        return Path(path)

    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", fake_dialog)
    monkeypatch.setattr(spectrum_panel, "write_spectrum_png", fake_write)
    try:
        combo = dialog.findChild(QtWidgets.QComboBox, "td_spectrum_x_axis_combo")
        export_button = dialog.findChild(QtWidgets.QPushButton, "frequency_spectrum_export_png_button")
        assert combo is not None and export_button is not None
        combo.setCurrentIndex(combo.findData("wavelength_nm"))
        export_button.click()

        points = captured["points"]
        assert isinstance(points, list)
        assert points == dialog._broadened
        assert all(point.x > 100.0 for point in points)
    finally:
        dialog.close()
