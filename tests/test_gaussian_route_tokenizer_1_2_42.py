from __future__ import annotations

from molecule_editor.core.gaussian_job_index import (
    _classify_job,
    _gaussian_route_keyword_names,
    _tokenize_gaussian_route,
)


def _flags(**overrides: bool) -> dict[str, bool]:
    values = {"td": False, "opt": False, "irc": False, "freq": False, "scan": False}
    values.update(overrides)
    return values


def test_1_2_42_stable_opt_value_is_not_geometry_optimization() -> None:
    route = "# stable=opt ub3pw91/def2svp"

    assert _gaussian_route_keyword_names(route) == ("stable", "ub3pw91/def2svp")
    assert _classify_job(route, _flags()) == "波動関数安定性計算"


def test_1_2_42_only_top_level_opt_keyword_counts_as_geometry_optimization() -> None:
    assert _classify_job("#p wb97xd/def2svp Opt=(TS,CalcFC)", _flags()) == "構造最適化"
    assert _classify_job("#p wb97xd/def2svp Opt(TS,CalcFC)", _flags()) == "構造最適化"
    assert _classify_job("#p stable=opt wb97xd/def2svp Opt", _flags()) == "構造最適化"
    assert _classify_job("#p scrf=(smd,solvent=opt) wb97xd/def2svp", _flags()) == "エネルギー計算"


def test_1_2_42_route_tokenizer_preserves_parenthesized_keyword_values() -> None:
    route = "#P UB3LYP/6-31G(d) Opt=(TS, CalcFC) Freq SCRF=(SMD, Solvent=Water)"

    assert _tokenize_gaussian_route(route) == (
        "#P",
        "UB3LYP/6-31G(d)",
        "Opt=(TS, CalcFC)",
        "Freq",
        "SCRF=(SMD, Solvent=Water)",
    )
    assert _gaussian_route_keyword_names(route) == (
        "ub3lyp/6-31g",
        "opt",
        "freq",
        "scrf",
    )


def test_1_2_42_route_tokenizer_repairs_gaussian_fixed_width_line_wraps() -> None:
    route = "# opt=(ts,calcfc) wb97xd/def2svp fr\n eq=noraman geom=\n allcheck guess=read"

    assert "freq" in _gaussian_route_keyword_names(route)
    assert "geom" in _gaussian_route_keyword_names(route)
    assert _classify_job(route, _flags()) == "構造最適化"


def test_1_2_42_existing_route_job_keywords_keep_their_classification() -> None:
    assert _classify_job("# Freq", _flags()) == "振動数計算"
    assert _classify_job("# IRC", _flags()) == "IRC"
    assert _classify_job("# TD=(NStates=10)", _flags()) == "TD-DFT"
    assert _classify_job("# TDA", _flags()) == "TD-DFT"
    assert _classify_job("# Opt Scan", _flags()) == "Scan"
