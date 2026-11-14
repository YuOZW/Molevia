from __future__ import annotations

import math

from molecule_editor.core.gaussian.models import ExcitedState, SpectrumPoint
from molecule_editor.core.gaussian.td import (
    HC_EV_NM,
    energy_ev_to_wavelength_nm,
    td_broadened_spectrum_for_display,
    td_stick_spectrum_for_display,
    transform_td_spectrum_axis,
)


def _states() -> list[ExcitedState]:
    return [
        ExcitedState(index=1, energy_ev=2.0, wavelength_nm=620.0, oscillator_strength=0.25),
        ExcitedState(index=2, energy_ev=4.0, wavelength_nm=None, oscillator_strength=0.50),
    ]


def test_energy_to_wavelength_conversion_is_finite_positive_only() -> None:
    assert energy_ev_to_wavelength_nm(2.0) == HC_EV_NM / 2.0
    assert energy_ev_to_wavelength_nm(0.0) is None
    assert energy_ev_to_wavelength_nm(-1.0) is None
    assert energy_ev_to_wavelength_nm(float("nan")) is None
    assert energy_ev_to_wavelength_nm(float("inf")) is None


def test_td_sticks_use_parser_wavelength_then_energy_fallback() -> None:
    points = td_stick_spectrum_for_display(_states(), "wavelength_nm")
    assert [(p.source_index, p.y) for p in points] == [(1, 0.25), (2, 0.50)]
    assert points[0].x == 620.0
    assert math.isclose(points[1].x, HC_EV_NM / 4.0, rel_tol=1e-12)


def test_broadened_wavelength_display_is_energy_domain_curve_transformed_and_sorted() -> None:
    energy_points = td_broadened_spectrum_for_display(_states(), "energy_ev", fwhm=0.20, step=0.10)
    wavelength_points = td_broadened_spectrum_for_display(_states(), "wavelength_nm", fwhm=0.20, step=0.10)

    expected = transform_td_spectrum_axis(energy_points, "wavelength_nm")
    assert wavelength_points == expected
    assert [p.x for p in wavelength_points] == sorted(p.x for p in wavelength_points)
    assert [p.y for p in wavelength_points] == [p.y for p in expected]
    assert all(p.x > 0.0 and math.isfinite(p.x) for p in wavelength_points)


def test_transform_back_to_energy_is_identity_for_energy_axis() -> None:
    points = [SpectrumPoint(2.0, 0.3, 1), SpectrumPoint(3.0, 0.5, 2)]
    assert transform_td_spectrum_axis(points, "energy_ev") == points
