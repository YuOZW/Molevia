from __future__ import annotations

from pathlib import Path

from molecule_editor.core.gaussian_job_index import _classify_job, _gaussian_stability_mode
from molecule_editor.core.gaussian_log import read_gaussian_log_all
from molecule_editor.gui.result_dashboard import result_dashboard_model_from_molecule


def _flags(**overrides: bool) -> dict[str, bool]:
    values = {"td": False, "opt": False, "irc": False, "freq": False, "scan": False}
    values.update(overrides)
    return values


def _stable_job(route: str) -> str:
    return f""" Entering Link 1 = /g16/l1.exe PID= 1234.
 ----------------------------------------------------------------------
 {route}
 ----------------------------------------------------------------------
 Stability regression
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          6           0        0.000000    0.000000    0.000000
      2          1           0        1.000000    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(UHF) =  -40.1234567890     A.U. after   8 cycles
 The wavefunction is stable under the perturbations considered.
 Normal termination of Gaussian 16
"""


def test_1_2_44_stable_and_stable_opt_are_dedicated_job_type() -> None:
    assert _classify_job("# Stable ub3pw91/def2svp", _flags()) == "波動関数安定性計算"
    assert _classify_job("# Stable=Opt ub3pw91/def2svp", _flags()) == "波動関数安定性計算"
    assert _classify_job("# Stable=(Opt,NoSymm) ub3pw91/def2svp", _flags()) == "波動関数安定性計算"


def test_1_2_44_stability_mode_distinguishes_check_and_wavefunction_optimization() -> None:
    assert _gaussian_stability_mode("# Stable ub3pw91/def2svp") == "check"
    assert _gaussian_stability_mode("# Stable=Opt ub3pw91/def2svp") == "optimize"
    assert _gaussian_stability_mode("# Stable=(Opt,NoSymm) ub3pw91/def2svp") == "optimize"
    assert _gaussian_stability_mode("# wb97xd/def2svp Opt") == ""


def test_1_2_44_explicit_geometry_opt_keeps_primary_optimization_type() -> None:
    route = "# wb97xd/def2svp Opt Stable=Opt"
    assert _classify_job(route, _flags()) == "構造最適化"
    assert _gaussian_stability_mode(route) == "optimize"


def test_1_2_44_reader_exposes_stability_metadata(tmp_path: Path) -> None:
    path = tmp_path / "stable_opt.log"
    path.write_text(_stable_job("# stable=opt ub3pw91/def2svp"), encoding="utf-8")

    mol = read_gaussian_log_all(str(path))[-1]

    assert mol.metadata["job_type"] == "波動関数安定性計算"
    assert mol.metadata["stability_mode"] == "optimize"
    assert mol.metadata["stability_mode_label"] == "Optimize wavefunction"
    assert mol.metadata["tree_kind"] == "gaussian_job_final"
    assert "Job 1: Wavefunction Stability" in mol.metadata["file_summary"]


def test_1_2_44_result_dashboard_shows_stability_mode(tmp_path: Path) -> None:
    path = tmp_path / "stable.log"
    path.write_text(_stable_job("# stable ub3pw91/def2svp"), encoding="utf-8")
    mol = read_gaussian_log_all(str(path))[-1]

    model = result_dashboard_model_from_molecule(mol)
    summary = model.section("Summary")
    assert summary is not None
    rows = {row.get("property"): row.get("value") for row in summary.rows}

    assert rows["ジョブ種類"] == "波動関数安定性計算"
    assert rows["安定性"] == "Check"
