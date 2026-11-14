from __future__ import annotations

from molecule_editor.core.gaussian.frequencies import (
    broaden_frequency_spectrum,
    frequencies_table,
    frequency_modes_from_molecules,
    frequency_stick_spectrum,
    spectrum_csv,
)
from molecule_editor.core.gaussian.parser import gaussian_analysis_from_molecules
from molecule_editor.core.gaussian.scans import convergence_csv, convergence_metrics_from_molecules, energy_profile_csv, energy_profile_from_molecules
from molecule_editor.core.gaussian.td import absorption_stick_spectrum, broaden_absorption_spectrum, td_states_from_molecules
from molecule_editor.core.models import Atom, Molecule


def _gaussian_frame(step: int, energy: float) -> Molecule:
    return Molecule(
        name=f"step {step}",
        path="calc.log",
        atoms=[Atom("H", 0, 0, 0), Atom("H", 0, 0, 0.74)],
        source_format="gaussian_log",
        read_only=True,
        metadata={
            "document_kind": "calculation",
            "job_type": "構造最適化",
            "job_index": 1,
            "optimization_step": step,
            "latest_energy_hartree": energy,
            "optimization_thresholds": [
                {"name": "Maximum Force", "value": 0.002, "threshold": 0.00045, "ok": False},
                {"name": "RMS Force", "value": 0.0003, "threshold": 0.0003, "ok": True},
            ],
        },
    )


def _freq_molecule() -> Molecule:
    mol = _gaussian_frame(1, -1.0)
    mol.metadata.update(
        {
            "job_type": "振動数計算",
            "frequencies": [
                {"index": 1, "frequency": 1000.0, "ir_intensity": 10.0, "raman_activity": 1.0, "displacements": [(0.1, 0, 0), (-0.1, 0, 0)]},
                {"index": 2, "frequency": 1500.0, "ir_intensity": 5.0, "raman_activity": 3.0},
            ],
        }
    )
    return mol


def _td_molecule() -> Molecule:
    mol = _gaussian_frame(1, -1.0)
    mol.metadata.update(
        {
            "job_type": "TD-DFT",
            "td_states": [
                {"index": 1, "energy_ev": 3.0, "wavelength_nm": 413.3, "oscillator_strength": 0.2},
                {"index": 2, "energy_ev": 4.0, "wavelength_nm": 310.0, "oscillator_strength": 0.5},
            ],
        }
    )
    return mol


def test_energy_profile_and_csv() -> None:
    frames = [_gaussian_frame(1, -10.0), _gaussian_frame(2, -10.5)]
    profile = energy_profile_from_molecules(frames)
    assert [p.step for p in profile] == [1.0, 2.0]
    assert profile[1].energy_hartree == -10.5
    csv_text = energy_profile_csv(profile)
    assert "relative_kcal_mol" in csv_text
    assert "-10.500000000000" in csv_text


def test_convergence_metrics_and_csv() -> None:
    metrics = convergence_metrics_from_molecules([_gaussian_frame(1, -1.0)])
    assert len(metrics) == 2
    assert metrics[0].name == "Maximum Force"
    assert "Maximum Force" in convergence_csv(metrics)


def test_frequency_spectrum_broadening_and_table() -> None:
    modes = frequency_modes_from_molecules([_freq_molecule()])
    assert len(modes) == 2
    sticks = frequency_stick_spectrum(modes, "ir")
    assert sticks[0].source_index == 1
    broadened = broaden_frequency_spectrum(modes, "ir", fwhm_cm1=10, step_cm1=5)
    assert broadened
    assert max(p.y for p in broadened) > 9.0
    table = frequencies_table(modes)
    assert table.rows[0]["frequency_cm1"] == 1000.0
    assert "Frequency" in spectrum_csv(sticks, "Frequency", "IR")


def test_td_spectrum_broadening() -> None:
    states = td_states_from_molecules([_td_molecule()])
    assert [s.index for s in states] == [1, 2]
    sticks = absorption_stick_spectrum(states)
    assert sticks[1].y == 0.5
    broadened = broaden_absorption_spectrum(states, fwhm=0.2, step=0.05)
    assert broadened
    assert max(p.y for p in broadened) > 0.45


def test_gaussian_analysis_bridge() -> None:
    mol = _freq_molecule()
    mol.metadata["td_states"] = _td_molecule().metadata["td_states"]
    summary = gaussian_analysis_from_molecules([mol])
    assert summary.job_count == 1
    assert len(summary.frequencies) == 2
    assert len(summary.excited_states) == 2
    assert {table.title for table in summary.tables} >= {"Frequencies", "TD-DFT excited states"}
