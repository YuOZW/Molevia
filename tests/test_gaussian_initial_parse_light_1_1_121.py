from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.gaussian_log import GaussianLazyDict, GaussianLazyList, read_gaussian_log_all


def _freq_log_text() -> str:
    return """
 Entering Link 1 = C:\\G16\\l1.exe PID=123
 ----------------------------------------------------------------------
 #p hf/sto-3g freq
 ----------------------------------------------------------------------
 Water freq
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          8           0        0.000000    0.000000    0.000000
      2          1           0        0.957200    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RHF) =  -75.0000000000     A.U. after   8 cycles
 Alpha  occ. eigenvalues --  -20.00000  -1.00000
 Alpha virt. eigenvalues --    0.50000   0.70000
 Frequencies --   1000.0000  1500.0000  3000.0000
 Red. masses --      1.0000     1.1000     1.2000
 Frc consts  --      0.5000     0.6000     0.7000
 IR Inten    --     10.0000    20.0000    30.0000
 Atom  AN      X      Y      Z        X      Y      Z        X      Y      Z
   1   8     0.1    0.0    0.0      0.0    0.1    0.0      0.0    0.0    0.1
   2   1    -0.1    0.0    0.0      0.0   -0.1    0.0      0.0    0.0   -0.1
 Normal termination of Gaussian
""".lstrip()


def _td_log_text() -> str:
    return """
 Entering Link 1 = C:\\G16\\l1.exe PID=456
 ----------------------------------------------------------------------
 #p td(nstates=2) b3lyp/sto-3g
 ----------------------------------------------------------------------
 TD test
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          6           0        0.000000    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RB3LYP) =  -37.0000000000     A.U. after   7 cycles
 Excitation energies and oscillator strengths:
 Excited State   1:      Singlet-A      3.0000 eV  413.28 nm  f=0.1000  <S**2>=0.000
 Excited State   2:      Singlet-A      4.0000 eV  310.00 nm  f=0.2000  <S**2>=0.000
 Normal termination of Gaussian
""".lstrip()


def test_gaussian_initial_parse_defers_frequency_orbital_history_and_messages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "freq.log"
    path.write_text(_freq_log_text(), encoding="utf-8")

    import molecule_editor.core.gaussian_log as glog

    forbidden = {
        "_parse_frequencies",
        "_parse_scf_history",
        "_parse_gaussian_messages",
        "_orbital_analysis_from_log",
    }

    def _fail(*_args, **_kwargs):  # noqa: ANN001, ANN202
        raise AssertionError("heavy Gaussian section parser was called during initial load")

    for name in forbidden:
        monkeypatch.setattr(glog, name, _fail)

    mol = read_gaussian_log_all(str(path))[0]

    assert mol.metadata["latest_energy_hartree"] == pytest.approx(-75.0)
    assert mol.metadata["lazy_gaussian_sections"] is True
    assert isinstance(mol.metadata["frequencies"], GaussianLazyList)
    assert isinstance(mol.metadata["scf_history"], GaussianLazyList)
    assert isinstance(mol.metadata["gaussian_messages"], GaussianLazyList)
    assert isinstance(mol.metadata["orbital_analysis"], GaussianLazyDict)
    assert mol.metadata["frequencies"].is_resolved is False
    assert mol.metadata["orbital_analysis"].is_resolved is False


def test_gaussian_lazy_frequency_and_orbital_payloads_resolve_on_access(tmp_path: Path) -> None:
    path = tmp_path / "freq.log"
    path.write_text(_freq_log_text(), encoding="utf-8")

    mol = read_gaussian_log_all(str(path))[0]
    freqs = mol.metadata["frequencies"]
    orbitals = mol.metadata["orbital_analysis"]

    assert isinstance(freqs, GaussianLazyList)
    assert isinstance(orbitals, GaussianLazyDict)
    assert freqs.is_resolved is False
    assert orbitals.is_resolved is False

    assert len(freqs) == 3
    assert freqs.is_resolved is True
    assert freqs[0]["frequency"] == pytest.approx(1000.0)

    orbital_rows = orbitals["orbitals"]
    assert orbitals.is_resolved is True
    assert len(orbital_rows) == 4
    assert orbitals["total_energy_hartree"] == pytest.approx(-75.0)


def test_gaussian_lazy_td_payload_resolves_on_access(tmp_path: Path) -> None:
    path = tmp_path / "td.log"
    path.write_text(_td_log_text(), encoding="utf-8")

    mol = read_gaussian_log_all(str(path))[0]
    states = mol.metadata["td_states"]

    assert isinstance(states, GaussianLazyList)
    assert states.is_resolved is False
    assert len(states) == 2
    assert states.is_resolved is True
    assert states[0]["energy_ev"] == pytest.approx(3.0)
