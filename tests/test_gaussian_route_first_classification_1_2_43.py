from __future__ import annotations

from molecule_editor.core.gaussian_job_index import _classify_job


def _flags(**overrides: bool) -> dict[str, bool]:
    values = {"td": False, "opt": False, "irc": False, "freq": False, "scan": False}
    values.update(overrides)
    return values


def test_1_2_43_explicit_freq_route_wins_over_optimization_output_marker() -> None:
    assert _classify_job("#N Geom=AllCheck Guess=TCheck RwB97XD/def2SVP Freq", _flags(opt=True, freq=True)) == "振動数計算"


def test_1_2_43_explicit_opt_route_wins_without_output_marker() -> None:
    assert _classify_job("#P wb97xd/def2svp Opt=(TS,CalcFC)", _flags()) == "構造最適化"


def test_1_2_43_route_with_no_job_keyword_is_not_overwritten_by_output_heuristics() -> None:
    assert _classify_job("#P wb97xd/def2svp Geom=AllCheck Guess=Read", _flags(opt=True, freq=True)) == "エネルギー計算"


def test_1_2_43_missing_route_uses_output_heuristic_fallback() -> None:
    assert _classify_job("", _flags(freq=True)) == "振動数計算"
    assert _classify_job("   ", _flags(opt=True)) == "構造最適化"
    assert _classify_job("", _flags(irc=True)) == "IRC"


def test_1_2_43_route_precedence_keeps_combined_calculation_rules() -> None:
    assert _classify_job("#P wb97xd/def2svp Opt Freq", _flags(freq=True)) == "構造最適化"
    assert _classify_job("#P wb97xd/def2svp TD=(NStates=10) Opt", _flags(td=True)) == "TD-DFT構造最適化"
    assert _classify_job("#P wb97xd/def2svp Opt Scan", _flags(scan=True)) == "Scan"
