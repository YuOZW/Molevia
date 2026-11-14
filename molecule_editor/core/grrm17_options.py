"""GUI-neutral catalogue and syntax helpers for frequently used GRRM17 options.

The catalogue intentionally describes only options Molevia can validate or
offer through its guided editor.  Lines outside this catalogue remain lossless
raw GRRM input and are never discarded by the parser or writer.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable


@dataclass(frozen=True)
class Grrm17OptionSpec:
    keyword: str
    label: str
    category: str
    value_kind: str = "text"  # integer, number, optional_number, choice, flag, text
    jobs: tuple[str, ...] = ()
    choices: tuple[str, ...] = ()
    description: str = ""

    def supports(self, job_type: str) -> bool:
        job = job_type.strip().upper()
        # SC-AFIR2 accepts the same SC options as SC-AFIR unless the manual
        # explicitly distinguishes it.
        if re.fullmatch(r"SC-AFIR(?:[2-9]|10)", job):
            job = "SC-AFIR"
        return not self.jobs or job in self.jobs


_ALL_AFIR = ("SC-AFIR", "SC-AFIR2", "MC-AFIR", "DS-AFIR")
_PATH_JOBS = ("IRC", "LUP", "REPATH", "RESTRUCT", "REENERGY")

# Keep this order independent from the order in which individual specifications
# were added.  The GUI uses it to present a small, predictable grouped list.
GRRM17_OPTION_CATEGORY_ORDER = (
    "探索", "SC-AFIR", "MC-AFIR", "DS-AFIR", "LUP", "IRC", "再精密化",
    "最適化", "経路", "結合・構造", "電子状態", "数値微分", "振動解析",
    "熱力学", "外部原子", "計算制御", "出力", "ランダム構造",
    "交差点", "ADDF", "2PSHS", "SCW",
)

# This remains deliberately declarative: it is shared by the dialog, parser,
# writer, validation, and future help links instead of duplicating keywords.
GRRM17_OPTION_CATALOG: tuple[Grrm17OptionSpec, ...] = (
    Grrm17OptionSpec("NFault", "探索停止: NFault", "探索", "integer", ("MC-AFIR",), description="新しい生成物が得られない経路数で停止します。"),
    Grrm17OptionSpec("NSample", "探索停止: NSample", "探索", "integer", ("MC-AFIR",), description="サンプル数で MC-AFIR を停止します。"),
    Grrm17OptionSpec("NLowest", "低エネルギー構造数", "探索", "integer", description="保持・選択する低エネルギー構造数です。"),
    Grrm17OptionSpec("NRUN", "実行回数", "探索", "integer"),
    Grrm17OptionSpec("MaxPATH", "MaxPATH", "探索", "integer", ("SC-AFIR",)),
    Grrm17OptionSpec("MaxEnergy", "最大エネルギー", "探索", "number", description="探索対象の上限エネルギーです。"),
    Grrm17OptionSpec("EQOnly", "EQOnly", "探索", "flag", ("ADDF", "LUP", "REPATH", "RESTRUCT", "SC-AFIR")),
    Grrm17OptionSpec("FirstOnly", "FirstOnly", "探索", "flag", ("ADDF", "SC-AFIR")),
    Grrm17OptionSpec("NoBondRearrange", "NoBondRearrange", "反応条件", "optional_number", _ALL_AFIR),
    Grrm17OptionSpec("SC=FindUDC", "非極大 DC を保存", "SC-AFIR", "flag", ("SC-AFIR", "SC-AFIR2")),
    Grrm17OptionSpec("SC=SingleSTEP", "SC 単一ステップ", "SC-AFIR", "flag", ("SC-AFIR", "SC-AFIR2")),
    Grrm17OptionSpec("MC=ReactivePathOnly", "反応性経路のみ", "MC-AFIR", "flag", ("MC-AFIR",)),
    Grrm17OptionSpec("Opt", "Opt", "最適化", "choice", choices=("Cartesian", "Fragment", "Fragment = Independent", "Loose", "Tight", "VeryLoose")),
    Grrm17OptionSpec("MaxOPTCYCL", "最適化最大サイクル", "最適化", "integer"),
    Grrm17OptionSpec("MaxStepSize", "最適化最大ステップ", "最適化", "number"),
    Grrm17OptionSpec("MinFC", "最適化初期 Hessian", "最適化", "integer"),
    Grrm17OptionSpec("NOFC", "Hessian を計算しない", "最適化", "flag"),
    Grrm17OptionSpec("DownDC", "DC の下り探索", "経路", "integer"),
    Grrm17OptionSpec("DownFC", "下り探索の Hessian", "経路", "integer"),
    Grrm17OptionSpec("DownSize", "DownSize", "経路", "integer", ("IRC", "DS-AFIR")),
    Grrm17OptionSpec("MaxIRCSTEP", "IRC 最大ステップ", "経路", "integer", _PATH_JOBS),
    Grrm17OptionSpec("PTOnly", "PTOnly", "再精密化", "flag", ("REPATH",)),
    Grrm17OptionSpec("NoPTSelection", "NoPTSelection", "再精密化", "flag", ("REPATH",)),
    # GRRM17 manual: general and numerical controls.
    Grrm17OptionSpec("BondConTarget", "BondConTarget", "結合・構造", "text"),
    Grrm17OptionSpec("DCDecTarget", "DCDecTarget", "結合・構造", "text"),
    Grrm17OptionSpec("Derivative", "Derivative", "数値微分", "choice", choices=("Energy", "Force")),
    Grrm17OptionSpec("Detect Error", "Detect Error", "計算制御", "flag"),
    Grrm17OptionSpec("DownInitSize", "DownInitSize", "経路", "integer", ("IRC", "DS-AFIR")),
    Grrm17OptionSpec("DownSize", "DownSize", "経路", "integer", ("IRC", "DS-AFIR")),
    Grrm17OptionSpec("DS=OrientOFF", "DS=OrientOFF", "DS-AFIR", "flag", ("DS-AFIR",)),
    Grrm17OptionSpec("DS=SingleSTEP", "DS=SingleSTEP", "DS-AFIR", "flag", ("DS-AFIR",)),
    Grrm17OptionSpec("DS-BETA", "DS-BETA", "DS-AFIR", "number", ("DS-AFIR",)),
    Grrm17OptionSpec("EigenCheck", "EigenCheck", "最適化", "flag"),
    Grrm17OptionSpec("NoEigenCheck", "NoEigenCheck", "最適化", "flag"),
    Grrm17OptionSpec("EQ-Selection", "EQ-Selection", "探索", "text", ("ADDF", "SC-AFIR")),
    Grrm17OptionSpec("Guess", "Guess", "電子状態", "text"),
    Grrm17OptionSpec("H2=DC", "H2=DC", "結合・構造", "flag"),
    Grrm17OptionSpec("HESLOW", "HESLOW", "電子状態", "text", ("MIN", "SADDLE")),
    Grrm17OptionSpec("HESSIAN GUESS", "HESSIAN GUESS", "最適化", "text", ("MIN", "SADDLE")),
    Grrm17OptionSpec("Hessian Update=Conventional", "Hessian Update=Conventional", "最適化", "flag"),
    Grrm17OptionSpec("InitSize", "InitSize", "ADDF", "integer", ("ADDF",)),
    Grrm17OptionSpec("KeepIntFiles", "KeepIntFiles", "出力", "flag"),
    Grrm17OptionSpec("KeepLUPPath", "KeepLUPPath", "探索", "flag", ("SC-AFIR",)),
    Grrm17OptionSpec("KeepSCPath", "KeepSCPath", "探索", "flag", ("SC-AFIR",)),
    Grrm17OptionSpec("LADD", "LADD", "ADDF", "integer", ("ADDF",)),
    Grrm17OptionSpec("LUP=OrientOFF", "LUP=OrientOFF", "LUP", "flag", ("LUP",)),
    Grrm17OptionSpec("LUP=SingleSTEP", "LUP=SingleSTEP", "LUP", "flag", ("LUP",)),
    Grrm17OptionSpec("LUPSize", "LUPSize", "LUP", "integer", ("LUP", "REPATH", "SC-AFIR", "DS-AFIR")),
    Grrm17OptionSpec("MaxLUPITR", "MaxLUPITR", "LUP", "integer", ("LUP", "REPATH", "SC-AFIR", "DS-AFIR")),
    Grrm17OptionSpec("SkipLUPInitialStage", "SkipLUPInitialStage", "LUP", "flag", ("LUP", "REPATH", "SC-AFIR", "DS-AFIR")),
    Grrm17OptionSpec("MatchAxes", "MatchAxes", "再精密化", "flag", ("RESTRUCT",)),
    Grrm17OptionSpec("MatchDecScale", "MatchDecScale", "探索", "number", ("SC-AFIR",)),
    Grrm17OptionSpec("MatchDecTarget", "MatchDecTarget", "探索", "text", ("SC-AFIR",)),
    Grrm17OptionSpec("MaxStepSize-S", "MaxStepSize-S", "最適化", "number"),
    Grrm17OptionSpec("Meta-IRC", "Meta-IRC", "IRC", "flag", ("IRC",)),
    Grrm17OptionSpec("MicroIt", "MicroIt", "外部原子", "text"),
    Grrm17OptionSpec("MO GUESS", "MO GUESS", "電子状態", "text"),
    Grrm17OptionSpec("ModelF", "ModelF", "交差点", "text"),
    Grrm17OptionSpec("Node", "Node", "2PSHS", "integer"),
    Grrm17OptionSpec("NoGuess", "NoGuess", "再精密化", "flag", ("RESTRUCT", "REENERGY")),
    Grrm17OptionSpec("NonScaled", "NonScaled", "SCW", "flag"),
    Grrm17OptionSpec("NumDiffE", "NumDiffE", "数値微分", "number"),
    Grrm17OptionSpec("NumDiffF", "NumDiffF", "数値微分", "number"),
    Grrm17OptionSpec("OptCheck", "OptCheck", "電子状態", "integer"),
    Grrm17OptionSpec("OptX", "OptX", "交差点", "text"),
    Grrm17OptionSpec("PerturbSize", "PerturbSize", "SC-AFIR", "integer", ("SC-AFIR",)),
    Grrm17OptionSpec("Pressure", "Pressure", "熱力学", "number"),
    Grrm17OptionSpec("Project", "Project", "振動解析", "flag"),
    Grrm17OptionSpec("RandBox-X", "RandBox-X", "ランダム構造", "text", ("MC-AFIR",)),
    Grrm17OptionSpec("RandBox-Y", "RandBox-Y", "ランダム構造", "text", ("MC-AFIR",)),
    Grrm17OptionSpec("RandBox-Z", "RandBox-Z", "ランダム構造", "text", ("MC-AFIR",)),
    Grrm17OptionSpec("RandDC", "RandDC", "ランダム構造", "integer", ("MC-AFIR",)),
    Grrm17OptionSpec("Read Part-n", "Read Part-n", "MC-AFIR", "text", ("MC-AFIR",)),
    Grrm17OptionSpec("ReadBareEnergy", "ReadBareEnergy", "探索", "flag"),
    Grrm17OptionSpec("ReDefinePath", "ReDefinePath", "SC-AFIR", "flag", ("SC-AFIR",)),
    Grrm17OptionSpec("RTemperature", "RTemperature", "SC-AFIR", "number", ("SC-AFIR",)),
    Grrm17OptionSpec("Saddle+IRC", "Saddle+IRC", "SADDLE", "flag", ("SADDLE",)),
    Grrm17OptionSpec("SaddleFC", "SaddleFC", "最適化", "integer", ("SADDLE",)),
    Grrm17OptionSpec("SC=InterOnly", "SC=InterOnly", "SC-AFIR", "flag", ("SC-AFIR",)),
    Grrm17OptionSpec("SC=IntraOnly", "SC=IntraOnly", "SC-AFIR", "flag", ("SC-AFIR",)),
    Grrm17OptionSpec("SC=NegativeOFF", "SC=NegativeOFF", "SC-AFIR", "flag", ("SC-AFIR",)),
    Grrm17OptionSpec("SC=PathPara", "SC=PathPara", "SC-AFIR", "text", ("SC-AFIR",), description="値は -m/M 形式で入力します。"),
    Grrm17OptionSpec("SC=StochasticON", "SC=StochasticON", "SC-AFIR", "flag", ("SC-AFIR",)),
    Grrm17OptionSpec("SC=UseSymmetry", "SC=UseSymmetry", "SC-AFIR", "flag", ("SC-AFIR",)),
    Grrm17OptionSpec("SC-HighLimit", "SC-HighLimit", "SC-AFIR", "text", ("SC-AFIR",)),
    Grrm17OptionSpec("SC-MaxDist", "SC-MaxDist", "SC-AFIR", "number", ("SC-AFIR",)),
    Grrm17OptionSpec("ScaleStructCheckThreshold", "ScaleStructCheckThreshold", "結合・構造", "number"),
    Grrm17OptionSpec("SCGO_mLatest", "SCGO_mLatest", "SC-AFIR", "integer", ("SC-AFIR",)),
    Grrm17OptionSpec("SCGO_nLowest", "SCGO_nLowest", "SC-AFIR", "integer", ("SC-AFIR",)),
    Grrm17OptionSpec("SCGO_pLatest", "SCGO_pLatest", "SC-AFIR", "integer", ("SC-AFIR",)),
    Grrm17OptionSpec("ShiftE", "ShiftE", "交差点", "number"),
    Grrm17OptionSpec("SkipIRC", "SkipIRC", "経路", "flag", ("LUP", "REPATH", "DS-AFIR")),
    Grrm17OptionSpec("SkipIRCMIN", "SkipIRCMIN", "経路", "flag", ("IRC", "LUP", "REPATH", "DS-AFIR")),
    Grrm17OptionSpec("SkipPT", "SkipPT", "再精密化", "flag", ("REPATH",)),
    Grrm17OptionSpec("SPHIGH", "SPHIGH", "電子状態", "text", ("MIN", "SADDLE")),
    Grrm17OptionSpec("Stable", "Stable", "電子状態", "text"),
    Grrm17OptionSpec("StructCheckThreshold", "StructCheckThreshold", "結合・構造", "text"),
    Grrm17OptionSpec("Symmetry number", "Symmetry number", "熱力学", "integer"),
    Grrm17OptionSpec("Temperature", "Temperature", "熱力学", "number"),
    Grrm17OptionSpec("UpDC", "UpDC", "ADDF", "integer", ("ADDF",)),
    Grrm17OptionSpec("UpFC", "UpFC", "ADDF", "integer", ("ADDF",)),
    Grrm17OptionSpec("UpSize", "UpSize", "ADDF", "integer", ("ADDF",)),
)

_BY_NORMALIZED_KEYWORD = {spec.keyword.casefold(): spec for spec in GRRM17_OPTION_CATALOG}


def grrm17_option_spec(keyword: str) -> Grrm17OptionSpec | None:
    return _BY_NORMALIZED_KEYWORD.get(str(keyword).strip().casefold())


def grrm17_option_categories() -> tuple[str, ...]:
    catalog_categories = {spec.category for spec in GRRM17_OPTION_CATALOG}
    ordered = [category for category in GRRM17_OPTION_CATEGORY_ORDER if category in catalog_categories]
    return tuple(ordered + sorted(catalog_categories.difference(ordered)))


def grrm17_option_specs_for_job(job_type: str) -> tuple[Grrm17OptionSpec, ...]:
    category_index = {category: index for index, category in enumerate(grrm17_option_categories())}
    return tuple(sorted(
        (spec for spec in GRRM17_OPTION_CATALOG if spec.supports(job_type)),
        key=lambda spec: (category_index.get(spec.category, len(category_index)), spec.keyword.casefold()),
    ))


def normalize_grrm17_option(keyword: str, value: str | None = None) -> tuple[str, str] | None:
    """Normalize a guided option while keeping its GRRM spelling canonical."""

    spec = grrm17_option_spec(keyword)
    if spec is None:
        return None
    text = "" if value is None else str(value).strip()
    if spec.value_kind == "flag":
        return (spec.keyword, "")
    if not text:
        return None
    if spec.value_kind == "integer":
        try:
            text = str(int(text))
        except ValueError:
            return None
    elif spec.value_kind in {"number", "optional_number"}:
        if spec.value_kind == "optional_number" and not text:
            return (spec.keyword, "")
        try:
            text = f"{float(text):g}"
        except ValueError:
            return None
    elif spec.value_kind == "choice":
        match = next((choice for choice in spec.choices if choice.casefold() == text.casefold()), None)
        if match is None:
            return None
        text = match
    return (spec.keyword, text)


def grrm17_option_line(keyword: str, value: str = "") -> str:
    """Render an already-normalized option as one GRRM Options line."""

    if keyword == "SC=PathPara" and value:
        return f"SC=PathPara{value}"
    return keyword if not value else f"{keyword}={value}"


_SIMPLE_OPTION = re.compile(r"^\s*([^=\s][^=]*?)(?:\s*=\s*(.*?))?\s*$")


def parse_guided_grrm17_options(lines: Iterable[str]) -> tuple[tuple[tuple[str, str], ...], tuple[str, ...]]:
    """Split known single-line options from unknown/raw lines.

    Blocks such as ``Add Interaction`` and ``GauInpB`` are intentionally left
    for the GRRM input parser because their boundaries matter.
    """

    guided: list[tuple[str, str]] = []
    raw: list[str] = []
    for original in lines:
        line = str(original).strip()
        if not line:
            continue
        match = _SIMPLE_OPTION.match(line)
        if not match:
            raw.append(line)
            continue
        normalized = normalize_grrm17_option(match.group(1).strip(), match.group(2) or "")
        if normalized is None:
            raw.append(line)
        else:
            guided.append(normalized)
    return tuple(guided), tuple(raw)


__all__ = [
    "GRRM17_OPTION_CATALOG", "Grrm17OptionSpec", "grrm17_option_categories",
    "grrm17_option_line", "grrm17_option_spec", "grrm17_option_specs_for_job",
    "normalize_grrm17_option", "parse_guided_grrm17_options",
]
