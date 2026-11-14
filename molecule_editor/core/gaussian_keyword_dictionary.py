from __future__ import annotations

"""Small Gaussian keyword dictionary and route validation helpers.

The goal is not to reproduce the full Gaussian manual.  This module keeps a
compact, version-tolerant dictionary that can drive UI tooltips and catch common
route-builder mistakes without blocking advanced raw-keyword workflows.
"""

from dataclasses import dataclass
import re
from typing import Iterable, Mapping


@dataclass(frozen=True)
class GaussianKeywordEntry:
    token: str
    category: str
    description: str
    examples: tuple[str, ...] = ()
    conflicts: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class GaussianKeywordIssue:
    severity: str
    code: str
    message: str
    token: str = ""


_METHOD_PREFIXES = ("R", "U", "RO")
_KNOWN_METHODS = {
    "HF",
    "B3LYP",
    "PBE0",
    "PBE",
    "M062X",
    "M06-2X",
    "WB97XD",
    "WB97X-D",
    "MP2",
    "CCSD(T)",
    "AM1",
    "PM3",
    "PM6",
    "PM7",
    "B97-3C",
    "HF-3C",
    "PBEH-3C",
}

_CATEGORY_LABELS = {
    "job": "ジョブ",
    "excited state": "励起状態",
    "convergence": "収束",
    "grid": "グリッド",
    "solvent": "溶媒",
    "dispersion": "分散補正",
    "population": "電子状態解析",
    "initial guess": "初期Guess",
    "geometry": "構造",
    "wavefunction": "波動関数",
    "property": "物性",
    "density": "電子密度",
}


_KEYWORDS: dict[str, GaussianKeywordEntry] = {
    "SP": GaussianKeywordEntry("SP", "job", "一点エネルギー計算。"),
    "OPT": GaussianKeywordEntry("Opt", "job", "構造最適化。", examples=("Opt", "Opt=(CalcFC,ModRedundant)")),
    "FREQ": GaussianKeywordEntry("Freq", "job", "振動数計算。", examples=("Freq", "Freq=(Raman)")),
    "IRC": GaussianKeywordEntry("IRC", "job", "固有反応座標（IRC）計算。", examples=("IRC=(CalcFC,Forward,MaxPoints=50)",)),
    "TD": GaussianKeywordEntry("TD", "excited state", "時間依存法による励起状態計算。", examples=("TD=(NStates=10,Root=1)",)),
    "SCF": GaussianKeywordEntry("SCF", "convergence", "SCF収束条件の設定。", examples=("SCF=(XQC,MaxCycle=256)",)),
    "INT": GaussianKeywordEntry("Int", "grid", "数値積分グリッドの設定。", examples=("Int=UltraFine",)),
    "SCRF": GaussianKeywordEntry("SCRF", "solvent", "連続誘電体による溶媒モデルの設定。", examples=("SCRF=(SMD,Solvent=water)",)),
    "EMPIRICALDISPERSION": GaussianKeywordEntry("EmpiricalDispersion", "dispersion", "経験的分散補正の設定。", examples=("EmpiricalDispersion=GD3BJ",)),
    "POP": GaussianKeywordEntry("Pop", "population", "電子密度分布・軌道解析の設定。", examples=("Pop=Full", "Pop=NBO")),
    "GUESS": GaussianKeywordEntry("Guess", "initial guess", "初期波動関数Guessの設定。", examples=("Guess=Read", "Guess=Mix")),
    "GEOM": GaussianKeywordEntry("Geom", "geometry", "構造座標の取得元を指定します。Link1ワークフローでよく使用します。", examples=("Geom=Check", "Geom=AllCheck")),
    "STABLE": GaussianKeywordEntry("Stable", "wavefunction", "波動関数の安定性解析。"),
    "NMR": GaussianKeywordEntry("NMR", "property", "NMR遮蔽定数などの物性計算。"),
    "DENSITY": GaussianKeywordEntry("Density", "density", "物性計算やCube生成に使用する電子密度を指定します。"),
}


def normalize_keyword_token(keyword: str) -> str:
    """Return a stable dictionary token for a Gaussian route keyword."""

    text = str(keyword or "").strip()
    text = text.lstrip("#pP ").strip()
    if not text:
        return ""
    # A method/basis token is handled separately.
    if "/" in text and not text.upper().startswith(("SCRF", "SCF", "OPT", "FREQ", "IRC", "TD")):
        return "METHOD/BASIS"
    token = re.split(r"[=(\s]", text, maxsplit=1)[0].strip()
    return token.upper()


def gaussian_keyword_dictionary() -> Mapping[str, GaussianKeywordEntry]:
    return dict(_KEYWORDS)


def lookup_keyword(keyword: str) -> GaussianKeywordEntry | None:
    token = normalize_keyword_token(keyword)
    return _KEYWORDS.get(token)


def keyword_tooltip_text(keyword: str) -> str:
    entry = lookup_keyword(keyword)
    if entry is None:
        return f"{keyword}: ユーザー定義または高度なGaussianキーワード"
    category = _CATEGORY_LABELS.get(entry.category, entry.category)
    lines = [f"{entry.token} [{category}]", entry.description]
    if entry.examples:
        lines.append("例: " + "; ".join(entry.examples))
    if entry.notes:
        lines.extend(entry.notes)
    return "\n".join(lines)


def _method_from_method_basis(keyword: str) -> str:
    method = str(keyword or "").split("/", 1)[0].strip().upper()
    for prefix in _METHOD_PREFIXES:
        if method.startswith(prefix) and method[len(prefix) :] in _KNOWN_METHODS:
            return method[len(prefix) :]
    return method


def analyze_route_keywords(keywords: Iterable[str]) -> tuple[GaussianKeywordIssue, ...]:
    """Return conservative route warnings for UI display.

    Unknown keywords are reported only as informational messages.  Advanced
    Gaussian users can still use raw keywords.
    """

    tokens: list[str] = []
    issues: list[GaussianKeywordIssue] = []
    method_seen = False
    job_tokens: list[str] = []
    for keyword in keywords:
        text = str(keyword or "").strip()
        if not text:
            continue
        token = normalize_keyword_token(text)
        tokens.append(token)
        if token == "METHOD/BASIS":
            method_seen = True
            method = _method_from_method_basis(text)
            if method and method not in _KNOWN_METHODS:
                issues.append(GaussianKeywordIssue("info", "gaussian.method.user", f"ユーザー定義メソッドとして扱います: {method}", text))
            continue
        if token in {"SP", "OPT", "FREQ", "IRC", "TD", "NMR"}:
            job_tokens.append(token)
        if token and token not in _KEYWORDS:
            issues.append(GaussianKeywordIssue("info", "gaussian.keyword.unknown", f"未登録または高度なGaussianキーワードのため、そのまま保持します: {text}", text))
    if not method_seen:
        issues.append(GaussianKeywordIssue("warning", "gaussian.method.missing", "Routeに明示的なメソッド／基底関数指定がありません。"))
    if "IRC" in job_tokens and "OPT" in job_tokens:
        issues.append(GaussianKeywordIssue("warning", "gaussian.irc.opt", "同一RouteにIRCとOptを指定するのは一般的ではありません。Link1ワークフローを検討してください。"))
    if "TD" in job_tokens and "FREQ" in job_tokens:
        issues.append(GaussianKeywordIssue("info", "gaussian.td.freq", "同一ステップにTDとFreqを指定する構成は可能ですが、一般的ではありません。"))
    if "GEOM" in tokens and "GUESS" not in tokens:
        issues.append(GaussianKeywordIssue("info", "gaussian.geom.guess", "Link1ジョブではGeom=Check/AllCheckとGuess=Readを併用することが一般的です。"))
    return tuple(issues)


__all__ = [
    "GaussianKeywordEntry",
    "GaussianKeywordIssue",
    "gaussian_keyword_dictionary",
    "lookup_keyword",
    "keyword_tooltip_text",
    "normalize_keyword_token",
    "analyze_route_keywords",
]
