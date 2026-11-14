from __future__ import annotations

"""Gaussian Link1 multi-step job planning helpers."""

from dataclasses import dataclass, replace
from typing import Iterable

from molecule_editor.core.calculation_input import CalculationInput, GaussianOptions, JobStep, JobType, Link0Options, Program


@dataclass(frozen=True)
class GaussianLink1StepDraft:
    job_type: JobType = JobType.OPTIMIZATION
    title_suffix: str = ""
    chk: str = ""
    oldchk: str = ""
    use_geom_check: bool = False
    use_guess_read: bool = False
    extra_keywords: tuple[str, ...] = ()

    def normalized_extra_keywords(self) -> tuple[str, ...]:
        keywords = list(self.extra_keywords)
        if self.use_geom_check and not any(k.lower().startswith("geom=") for k in keywords):
            keywords.append("Geom=Check")
        if self.use_guess_read and not any(k.lower().startswith("guess=") for k in keywords):
            keywords.append("Guess=Read")
        return tuple(dict.fromkeys(k.strip() for k in keywords if k.strip()))


@dataclass(frozen=True)
class GaussianLink1Plan:
    drafts: tuple[GaussianLink1StepDraft, ...]

    @property
    def step_count(self) -> int:
        return len(self.drafts)

    def summary_text(self) -> str:
        if not self.drafts:
            return "No Link1 steps."
        lines = []
        for index, draft in enumerate(self.drafts, start=1):
            flags = []
            if draft.chk:
                flags.append(f"chk={draft.chk}")
            if draft.oldchk:
                flags.append(f"oldchk={draft.oldchk}")
            if draft.use_geom_check:
                flags.append("Geom=Check")
            if draft.use_guess_read:
                flags.append("Guess=Read")
            lines.append(f"{index}. {draft.job_type.value} {draft.title_suffix} " + ", ".join(flags))
        return "\n".join(line.rstrip() for line in lines)


def default_link1_plan(title: str = "molecule") -> GaussianLink1Plan:
    chk = f"{title}.chk" if not str(title).lower().endswith(".chk") else str(title)
    return GaussianLink1Plan(
        drafts=(
            GaussianLink1StepDraft(JobType.OPTIMIZATION, "opt", chk=chk),
            GaussianLink1StepDraft(JobType.FREQUENCY, "freq", chk=chk, oldchk=chk, use_geom_check=True, use_guess_read=True),
        )
    )


def draft_from_step(step: JobStep, *, index: int = 0) -> GaussianLink1StepDraft:
    g = step.gaussian_options
    keywords = tuple(g.extra_keywords)
    return GaussianLink1StepDraft(
        job_type=step.job_type,
        title_suffix=step.title_suffix or f"step {index + 1}",
        chk=g.link0.chk,
        oldchk=g.link0.oldchk,
        use_geom_check=any(k.lower().startswith("geom=check") for k in keywords),
        use_guess_read=(g.guess == "Guess=Read" or any(k.lower().startswith("guess=read") for k in keywords)),
        extra_keywords=keywords,
    )


def plan_from_calculation(calc: CalculationInput) -> GaussianLink1Plan:
    return GaussianLink1Plan(tuple(draft_from_step(step, index=i) for i, step in enumerate(calc.steps)))


def apply_draft_to_step(base_step: JobStep, draft: GaussianLink1StepDraft, *, default_chk: str) -> JobStep:
    options = base_step.gaussian_options
    link0 = replace(
        options.link0,
        chk=draft.chk.strip() or default_chk,
        oldchk=draft.oldchk.strip(),
    )
    extra = draft.normalized_extra_keywords()
    guess = "Guess=Read" if draft.use_guess_read else options.guess
    gaussian_options = replace(options, link0=link0, extra_keywords=extra, guess=guess)
    return replace(base_step, job_type=draft.job_type, title_suffix=draft.title_suffix, gaussian_options=gaussian_options)


def build_link1_calculation(base_calc: CalculationInput, plan: GaussianLink1Plan | Iterable[GaussianLink1StepDraft]) -> CalculationInput:
    if base_calc.program != Program.GAUSSIAN:
        raise ValueError("Link1 plans are only valid for Gaussian calculations.")
    drafts = tuple(plan.drafts if isinstance(plan, GaussianLink1Plan) else plan)
    if not drafts:
        return base_calc
    default_chk = base_calc.first_step.gaussian_options.link0.chk or f"{base_calc.title}.chk"
    steps = tuple(apply_draft_to_step(base_calc.first_step, draft, default_chk=default_chk) for draft in drafts)
    return replace(base_calc, steps=steps)


__all__ = [
    "GaussianLink1StepDraft",
    "GaussianLink1Plan",
    "default_link1_plan",
    "draft_from_step",
    "plan_from_calculation",
    "apply_draft_to_step",
    "build_link1_calculation",
]
