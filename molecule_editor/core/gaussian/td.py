from __future__ import annotations

import math
from typing import List, Optional, Sequence

from molecule_editor.core.models import Molecule
from molecule_editor.core.gaussian.frequencies import gaussian_broadened_curve, spectrum_csv
from molecule_editor.core.gaussian.models import ExcitedState, SpectrumPoint, TableColumn, TableData


HC_EV_NM = 1239.8419843320026


def td_states_from_molecules(molecules: Sequence[Molecule]) -> List[ExcitedState]:
    for mol in molecules:
        states = td_states_from_metadata(mol.metadata or {})
        if states:
            return states
    return []


def td_states_from_metadata(metadata: dict) -> List[ExcitedState]:
    out: List[ExcitedState] = []
    for i, item in enumerate(metadata.get("td_states") or [], start=1):
        if not isinstance(item, dict):
            continue
        try:
            energy = float(item.get("energy_ev"))
        except Exception:
            continue
        out.append(
            ExcitedState(
                index=int(item.get("index") or i),
                energy_ev=energy,
                wavelength_nm=_float_or_none(item.get("wavelength_nm")),
                oscillator_strength=_float_or_none(item.get("oscillator_strength")),
                summary=str(item.get("line") or item.get("summary") or ""),
                raw=dict(item),
            )
        )
    return out


def absorption_stick_spectrum(states: Sequence[ExcitedState], x_axis: str = "energy_ev") -> List[SpectrumPoint]:
    points: List[SpectrumPoint] = []
    use_wavelength = x_axis.lower().startswith("wave")
    for st in states:
        x = st.wavelength_nm if use_wavelength else st.energy_ev
        y = st.oscillator_strength
        if x is None or y is None:
            continue
        points.append(SpectrumPoint(x=float(x), y=float(y), source_index=st.index))
    return points


def energy_ev_to_wavelength_nm(energy_ev: object) -> Optional[float]:
    """Convert a positive finite electronic-transition energy to wavelength."""

    try:
        energy = float(energy_ev)  # type: ignore[arg-type]
    except Exception:
        return None
    if not math.isfinite(energy) or energy <= 0.0:
        return None
    return HC_EV_NM / energy


def td_stick_spectrum_for_display(
    states: Sequence[ExcitedState],
    x_axis: str = "energy_ev",
) -> List[SpectrumPoint]:
    """Return TD sticks in the requested display unit without changing states.

    Gaussian normally reports both energy and wavelength.  For wavelength
    display, preserve the parser-provided wavelength when it is usable and
    fall back to the energy conversion for readers/fixtures that only provide
    ``energy_ev``.
    """

    if not _uses_wavelength_axis(x_axis):
        return absorption_stick_spectrum(states, "energy_ev")

    points: List[SpectrumPoint] = []
    for state in states:
        intensity = state.oscillator_strength
        if intensity is None:
            continue
        try:
            y = float(intensity)
        except Exception:
            continue
        if not math.isfinite(y):
            continue

        wavelength = _positive_finite_or_none(state.wavelength_nm)
        if wavelength is None:
            wavelength = energy_ev_to_wavelength_nm(state.energy_ev)
        if wavelength is None:
            continue
        points.append(SpectrumPoint(x=wavelength, y=y, source_index=state.index))
    return points


def transform_td_spectrum_axis(
    points: Sequence[SpectrumPoint],
    x_axis: str = "energy_ev",
) -> List[SpectrumPoint]:
    """Transform an energy-domain TD series to its requested display axis.

    The input is intentionally interpreted as energy-domain data.  This keeps
    Gaussian broadening defined in eV even when the plotted x coordinates are
    shown as wavelength.  Wavelength points are sorted after the nonlinear
    conversion so plots run from shorter to longer wavelength left-to-right.
    """

    if not _uses_wavelength_axis(x_axis):
        return list(points)

    transformed: List[SpectrumPoint] = []
    for point in points:
        wavelength = energy_ev_to_wavelength_nm(point.x)
        if wavelength is None:
            continue
        try:
            y = float(point.y)
        except Exception:
            continue
        if not math.isfinite(y):
            continue
        transformed.append(SpectrumPoint(x=wavelength, y=y, source_index=point.source_index))
    transformed.sort(key=lambda point: point.x)
    return transformed


def td_broadened_spectrum_for_display(
    states: Sequence[ExcitedState],
    x_axis: str = "energy_ev",
    *,
    fwhm: float = 0.25,
    step: float = 0.01,
    x_min: Optional[float] = None,
    x_max: Optional[float] = None,
) -> List[SpectrumPoint]:
    """Build TD broadening in eV and transform only its display coordinates."""

    energy_curve = broaden_absorption_spectrum(
        states,
        "energy_ev",
        fwhm=fwhm,
        step=step,
        x_min=x_min,
        x_max=x_max,
    )
    return transform_td_spectrum_axis(energy_curve, x_axis)


def broaden_absorption_spectrum(
    states: Sequence[ExcitedState],
    x_axis: str = "energy_ev",
    fwhm: float = 0.25,
    step: float = 0.01,
    x_min: Optional[float] = None,
    x_max: Optional[float] = None,
) -> List[SpectrumPoint]:
    return gaussian_broadened_curve(absorption_stick_spectrum(states, x_axis), fwhm=fwhm, step=step, x_min=x_min, x_max=x_max)


def td_states_table(states: Sequence[ExcitedState]) -> TableData:
    return TableData(
        title="TD-DFT excited states",
        columns=(
            TableColumn("index", "State"),
            TableColumn("energy_ev", "Energy / eV"),
            TableColumn("wavelength_nm", "Wavelength / nm"),
            TableColumn("oscillator_strength", "Oscillator strength"),
        ),
        rows=tuple({
            "index": s.index,
            "energy_ev": s.energy_ev,
            "wavelength_nm": s.wavelength_nm,
            "oscillator_strength": s.oscillator_strength,
        } for s in states),
    )


def _float_or_none(value: object) -> Optional[float]:
    try:
        return float(value)  # type: ignore[arg-type]
    except Exception:
        return None


def _positive_finite_or_none(value: object) -> Optional[float]:
    parsed = _float_or_none(value)
    if parsed is None or not math.isfinite(parsed) or parsed <= 0.0:
        return None
    return parsed


def _uses_wavelength_axis(x_axis: str) -> bool:
    key = str(x_axis or "").strip().lower()
    return key.startswith("wave") or key in {"nm", "wavelength_nm"}
