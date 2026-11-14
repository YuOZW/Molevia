from __future__ import annotations

"""GUI-neutral Gaussian route builder model."""

from dataclasses import dataclass, replace
from typing import Iterable

from molecule_editor.core.calculation_input import GaussianOptions, JobStep, JobType
from molecule_editor.core.gaussian_keyword_dictionary import GaussianKeywordIssue, analyze_route_keywords
from molecule_editor.core.gaussian_keywords import route_keywords, route_section


@dataclass(frozen=True)
class GaussianRouteTemplate:
    template_id: str
    label: str
    job_type: JobType
    description: str
    options: GaussianOptions


@dataclass(frozen=True)
class GaussianRouteBuildResult:
    job_type: JobType
    options: GaussianOptions
    keywords: tuple[str, ...]
    route_text: str
    issues: tuple[GaussianKeywordIssue, ...] = ()

    @property
    def has_warnings(self) -> bool:
        return any(issue.severity in {"warning", "error"} for issue in self.issues)

    def summary_text(self) -> str:
        lines = [self.route_text]
        if self.issues:
            lines.append("")
            lines.append("検証:")
            severity_labels = {"info": "情報", "warning": "警告", "error": "エラー"}
            lines.extend(f"- {severity_labels.get(issue.severity, issue.severity)}: {issue.message}" for issue in self.issues)
        return "\n".join(lines)


def build_gaussian_route(job_type: JobType, options: GaussianOptions, *, verbose: bool = True) -> GaussianRouteBuildResult:
    keywords = tuple(route_keywords(job_type, options))
    return GaussianRouteBuildResult(
        job_type=job_type,
        options=options,
        keywords=keywords,
        route_text=route_section(job_type, options, verbose=verbose),
        issues=analyze_route_keywords(keywords),
    )


def replace_extra_keywords(options: GaussianOptions, raw_keywords: str | Iterable[str]) -> GaussianOptions:
    if isinstance(raw_keywords, str):
        keywords = tuple(part.strip() for part in raw_keywords.split() if part.strip())
    else:
        keywords = tuple(str(part).strip() for part in raw_keywords if str(part).strip())
    return replace(options, extra_keywords=keywords)


def route_template(template_id: str) -> GaussianRouteTemplate:
    templates = {template.template_id: template for template in default_route_templates()}
    try:
        return templates[template_id]
    except KeyError as exc:
        raise KeyError(f"Unknown Gaussian route template: {template_id}") from exc


def default_route_templates() -> tuple[GaussianRouteTemplate, ...]:
    base = GaussianOptions()
    return (
        GaussianRouteTemplate(
            "opt_freq_smd",
            "Opt + Freq / SMD",
            JobType.OPT_FREQ,
            "SMD溶媒モデルを使用し、構造最適化後に振動数計算を行うテンプレート。",
            replace(base, solvent_method="SMD", solvent="water", opt_option="CalcFC", freq_option="Raman"),
        ),
        GaussianRouteTemplate(
            "td_after_opt",
            "TD after optimized geometry",
            JobType.TD,
            "Geom=Check / Guess=Readを用いるLink1ステップ向けのTD計算テンプレート。",
            replace(base, td=replace(base.td, enabled=True), extra_keywords=("Geom=Check", "Guess=Read"), guess="Guess=Read"),
        ),
        GaussianRouteTemplate(
            "irc_forward",
            "IRC forward",
            JobType.IRC,
            "CalcFCを使用するForward方向のIRC計算テンプレート。",
            replace(base, irc_direction="Forward", irc_maxpoints=50),
        ),
        GaussianRouteTemplate(
            "nmr",
            "NMR shielding",
            JobType.NMR,
            "NMR物性計算テンプレート。",
            base,
        ),
        GaussianRouteTemplate(
            "pop_full_stable",
            "Population + stability check",
            JobType.ENERGY,
            "完全なPopulation解析と波動関数安定性確認を行う一点計算テンプレート。",
            replace(base, population="Pop=Full", extra_keywords=("Stable=Opt",)),
        ),
    )


def step_from_template(template_id: str) -> JobStep:
    template = route_template(template_id)
    return JobStep(job_type=template.job_type, title_suffix=template.label, gaussian_options=template.options)


__all__ = [
    "GaussianRouteTemplate",
    "GaussianRouteBuildResult",
    "build_gaussian_route",
    "replace_extra_keywords",
    "default_route_templates",
    "route_template",
    "step_from_template",
]
