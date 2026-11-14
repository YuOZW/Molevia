from __future__ import annotations

from pathlib import Path

from molecule_editor.core.gaussian_job_index import build_gaussian_job_index
from molecule_editor.core.gaussian_log import read_gaussian_log_all


def _index(route: str, body: str = ""):
    lines = body.splitlines()
    return build_gaussian_job_index(
        lines,
        0,
        len(lines),
        route_text=route,
        optimization_row_names=("Maximum Force", "RMS Force", "Maximum Displacement", "RMS Displacement"),
    )


def _gaussian_job(route: str, *, extra: str = "", title: str = "Regression") -> str:
    return f""" Entering Link 1 = /g16/l1.exe PID= 1234.
 ----------------------------------------------------------------------
 {route}
 ----------------------------------------------------------------------
 {title}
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
 SCF Done:  E(RB3LYP) =  -40.1234567890     A.U. after   8 cycles
 {extra}
 Normal termination of Gaussian 16
"""


def test_1_2_45_route_metadata_records_frequency_source_and_requested_analysis() -> None:
    idx = _index("#N Geom=AllCheck Guess=TCheck RwB97XD/def2SVP Freq", "Optimization completed\nFrequencies -- 100.0 200.0 300.0")

    assert idx.job_type == "振動数計算"
    assert idx.calculation_type == "frequency"
    assert idx.calculation_type_label == "Frequency"
    assert idx.calculation_type_source == "route"
    assert idx.route_keywords[-1] == "freq"
    assert idx.requested_analyses == ("frequency",)


def test_1_2_45_stable_opt_metadata_keeps_wavefunction_optimization_distinct() -> None:
    idx = _index("# Stable=Opt UB3PW91/Def2SVP")

    assert idx.job_type == "波動関数安定性計算"
    assert idx.calculation_type == "wavefunction_stability"
    assert idx.calculation_type_label == "Wavefunction Stability"
    assert idx.calculation_type_source == "route"
    assert idx.requested_analyses == ("wavefunction_stability",)
    assert idx.stability_mode == "optimize"


def test_1_2_45_combined_route_preserves_all_requested_analyses() -> None:
    idx = _index("#P wb97xd/def2svp Opt=(TS,CalcFC) Freq Stable=Opt")

    assert idx.job_type == "構造最適化"
    assert idx.calculation_type == "optimization"
    assert idx.requested_analyses == ("optimization", "frequency", "wavefunction_stability")
    assert idx.stability_mode == "optimize"


def test_1_2_45_missing_route_marks_output_heuristic_source() -> None:
    idx = _index("", "Frequencies -- 123.4 234.5 345.6")

    assert idx.job_type == "振動数計算"
    assert idx.calculation_type == "frequency"
    assert idx.calculation_type_source == "output_heuristic"
    assert idx.route_keywords == ()
    assert idx.requested_analyses == ("frequency",)


def test_1_2_45_reader_propagates_classification_metadata_for_minor_style_freq(tmp_path: Path) -> None:
    path = tmp_path / "minor-trans_TS34-regression.out"
    path.write_text(
        _gaussian_job(
            "#N Geom=AllCheck Guess=TCheck SCRF=Check GenChk RwB97XD/def2SVP Freq",
            extra="Berny optimization.\n Optimization completed on the basis of negligible forces.\n -- Stationary point found.\n Frequencies -- 100.0 200.0 300.0",
        ),
        encoding="utf-8",
    )

    mol = read_gaussian_log_all(str(path))[-1]
    assert mol.metadata["job_type"] == "振動数計算"
    assert mol.metadata["calculation_type"] == "frequency"
    assert mol.metadata["calculation_type_source"] == "route"
    assert tuple(mol.metadata["requested_analyses"]) == ("frequency",)


def test_1_2_45_major_style_frequency_job_remains_frequency(tmp_path: Path) -> None:
    path = tmp_path / "major-trans_TS34-regression.out"
    path.write_text(
        _gaussian_job(
            "#N Geom=AllCheck Guess=TCheck SCRF=Check GenChk RwB97XD/def2SVP Freq",
            extra="Berny optimization.\n Frequencies -- 100.0 200.0 300.0",
        ),
        encoding="utf-8",
    )

    mol = read_gaussian_log_all(str(path))[-1]
    assert mol.metadata["job_type"] == "振動数計算"
    assert mol.metadata["calculation_type"] == "frequency"
    assert mol.metadata["calculation_type_source"] == "route"


def test_1_2_45_explicit_geometry_optimization_metadata_is_route_derived() -> None:
    idx = _index("#P wb97xd/def2svp Opt=(TS,CalcFC)", "Optimization completed\n-- Stationary point found.")

    assert idx.job_type == "構造最適化"
    assert idx.calculation_type == "optimization"
    assert idx.calculation_type_label == "Optimization"
    assert idx.calculation_type_source == "route"
    assert idx.requested_analyses == ("optimization",)


def test_1_2_45_reader_propagates_stable_opt_metadata_for_tosyl_style_job(tmp_path: Path) -> None:
    path = tmp_path / "tosyl-indole-stable-regression.log"
    path.write_text(
        _gaussian_job(
            "# Stable=Opt UB3PW91/Def2SVP",
            extra="The wavefunction is stable under the perturbations considered.",
        ),
        encoding="utf-8",
    )

    mol = read_gaussian_log_all(str(path))[-1]
    assert mol.metadata["job_type"] == "波動関数安定性計算"
    assert mol.metadata["calculation_type"] == "wavefunction_stability"
    assert mol.metadata["calculation_type_label"] == "Wavefunction Stability"
    assert mol.metadata["calculation_type_source"] == "route"
    assert tuple(mol.metadata["requested_analyses"]) == ("wavefunction_stability",)
    assert mol.metadata["stability_mode"] == "optimize"
