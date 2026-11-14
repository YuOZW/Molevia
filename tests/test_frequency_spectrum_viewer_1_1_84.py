from __future__ import annotations

from pathlib import Path

from molecule_editor.core.gaussian.frequencies import (
    FrequencySpectrumExportBundle,
    broaden_frequency_spectrum,
    frequencies_table,
    frequency_peak_to_mode_index,
    frequency_spectrum_export_bundle,
    frequency_table_rows,
    scaled_frequency_modes,
    write_spectrum_png,
)
from molecule_editor.core.gaussian.models import FrequencyMode, SpectrumPoint


def _modes() -> list[FrequencyMode]:
    return [
        FrequencyMode(index=1, frequency_cm1=-123.456, ir_intensity=7.5, raman_activity=1.2),
        FrequencyMode(index=2, frequency_cm1=1600.0, ir_intensity=42.0, raman_activity=8.0),
        FrequencyMode(index=3, frequency_cm1=3050.0, ir_intensity=11.0, raman_activity=3.5),
    ]


def test_1_1_84_frequency_table_marks_imaginary_and_scaled_modes() -> None:
    rows = frequency_table_rows(_modes(), scale_factor=0.98)

    assert rows[0]["imaginary"] is True
    assert rows[0]["marker"] == "imaginary"
    assert rows[0]["scaled_frequency_cm1"] == -120.987
    assert rows[1]["ir_intensity"] == 42.0
    assert rows[1]["raman_activity"] == 8.0

    table = frequencies_table(_modes(), scale_factor=0.98)
    assert any(col.key == "scaled_frequency_cm1" for col in table.columns)
    assert table.rows[0]["marker"] == "imaginary"


def test_1_1_84_peak_click_helper_selects_mode_index_with_scale_factor() -> None:
    assert frequency_peak_to_mode_index(_modes(), 1568.1, scale_factor=0.98, tolerance_cm1=2.0) == 2
    assert frequency_peak_to_mode_index(_modes(), -120.9, scale_factor=0.98, tolerance_cm1=2.0) == 1
    assert frequency_peak_to_mode_index(_modes(), 2500.0, scale_factor=0.98, tolerance_cm1=5.0) is None


def test_1_1_84_scaled_modes_and_broadened_spectrum_use_scale_factor() -> None:
    scaled = scaled_frequency_modes(_modes(), scale_factor=0.5)
    assert scaled[1].frequency_cm1 == 800.0
    broadened = broaden_frequency_spectrum(_modes(), "ir", fwhm_cm1=10.0, step_cm1=5.0, scale_factor=0.5)
    assert broadened
    assert min(p.x for p in broadened) < 800.0 < max(p.x for p in broadened)


def test_1_1_84_spectrum_export_bundle_contains_csv_and_png(tmp_path: Path) -> None:
    bundle = frequency_spectrum_export_bundle(_modes(), kind="ir", scale_factor=1.0, fwhm_cm1=8.0, step_cm1=4.0)
    assert isinstance(bundle, FrequencySpectrumExportBundle)
    assert "Scaled frequency" in bundle.table_csv
    assert "source_index" in bundle.sticks_csv
    assert "source_index" in bundle.broadened_csv

    png = tmp_path / "ir_spectrum.png"
    write_spectrum_png(png, [SpectrumPoint(100.0, 1.0, 1), SpectrumPoint(200.0, 2.0, 2)], title="IR")
    assert png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert png.stat().st_size > 100
