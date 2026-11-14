from __future__ import annotations

"""Gaussian formchk/cubegen post-processing plan helpers."""

from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Iterable

from molecule_editor.core.calculation_input import CalculationInput, Program
from molecule_editor.core.remote_jobs import RemoteJobPackage
from molecule_editor.core.remote_paths import shell_quote
from molecule_editor.core.remote_profiles import RemoteProfile


@dataclass(frozen=True)
class GaussianPostprocessOptions:
    run_formchk: bool = False
    cube_requests: tuple[str, ...] = ()
    mo_indices: tuple[int, ...] = ()
    grid: str = "-2 h"

    @property
    def needs_postprocess(self) -> bool:
        return self.run_formchk or bool(self.cube_requests) or bool(self.mo_indices)


@dataclass(frozen=True)
class GaussianPostprocessPlan:
    chk_file: str
    fchk_file: str
    commands: tuple[str, ...]
    expected_files: tuple[str, ...]
    warnings: tuple[str, ...] = ()

    def script_block(self) -> str:
        if not self.commands:
            return ""
        lines = ["", "# Molevia Gaussian post-processing"]
        lines.extend(self.commands)
        return "\n".join(lines).rstrip() + "\n"


def _first_gaussian_options(calc: CalculationInput):
    return calc.first_step.gaussian_options


def _chk_name(calc: CalculationInput) -> str:
    chk = _first_gaussian_options(calc).link0.chk.strip() or f"{calc.title}.chk"
    return chk if chk.lower().endswith(".chk") else chk + ".chk"


def _fchk_name(calc: CalculationInput) -> str:
    return f"{calc.title}.fchk"


def _fmt_template(template: str, **values: str) -> str:
    try:
        return template.format(**{key: shell_quote(value) for key, value in values.items()})
    except KeyError:
        # Keep a custom command usable even when it does not use all documented
        # placeholders.  Missing placeholders should be obvious in the preview.
        return template


def build_gaussian_postprocess_plan(calc: CalculationInput, profile: RemoteProfile, options: GaussianPostprocessOptions) -> GaussianPostprocessPlan:
    if calc.program != Program.GAUSSIAN:
        raise ValueError("Gaussian post-processing requires a Gaussian CalculationInput.")
    chk = _chk_name(calc)
    fchk = _fchk_name(calc)
    commands: list[str] = []
    files: list[str] = []
    warnings: list[str] = []
    formchk_template = getattr(profile, "formchk_command", "formchk {chk} {fchk}") or "formchk {chk} {fchk}"
    cubegen_template = getattr(profile, "cubegen_command", "cubegen 0 {request} {fchk} {cube} {grid}") or "cubegen 0 {request} {fchk} {cube} {grid}"
    if options.run_formchk or options.cube_requests or options.mo_indices:
        commands.append(_fmt_template(formchk_template, chk=chk, fchk=fchk))
        files.append(fchk)
    for request in options.cube_requests:
        req = str(request).strip()
        if not req:
            continue
        cube = f"{calc.title}_{req.replace('=', '_').replace(' ', '_')}.cube"
        commands.append(_fmt_template(cubegen_template, request=req, chk=chk, fchk=fchk, cube=cube, grid=options.grid))
        files.append(cube)
    for mo_index in options.mo_indices:
        cube = f"{calc.title}_MO{int(mo_index)}.cube"
        commands.append(_fmt_template(cubegen_template, request=f"MO={int(mo_index)}", chk=chk, fchk=fchk, cube=cube, grid=options.grid))
        files.append(cube)
    if options.needs_postprocess and not commands:
        warnings.append("Post-processing was requested but no commands were generated.")
    return GaussianPostprocessPlan(chk, fchk, tuple(commands), tuple(dict.fromkeys(files)), tuple(warnings))


def append_postprocess_to_submit_script(script_text: str, plan: GaussianPostprocessPlan) -> str:
    block = plan.script_block()
    if not block:
        return script_text
    text = script_text.rstrip() + "\n"
    # Shell scheduler marks completion with a touch command.  Insert postprocess
    # before that marker when possible so .done means all requested files exist.
    marker = "\ntouch "
    if marker in text:
        head, tail = text.rsplit(marker, 1)
        return head.rstrip() + "\n" + block + marker.lstrip("\n") + tail
    return text + block


def append_postprocess_to_package(package: RemoteJobPackage, calc: CalculationInput, profile: RemoteProfile, options: GaussianPostprocessOptions) -> RemoteJobPackage:
    plan = build_gaussian_postprocess_plan(calc, profile, options)
    script = append_postprocess_to_submit_script(package.submit_script_text, plan)
    return replace(package, submit_script_text=script)


__all__ = [
    "GaussianPostprocessOptions",
    "GaussianPostprocessPlan",
    "build_gaussian_postprocess_plan",
    "append_postprocess_to_submit_script",
    "append_postprocess_to_package",
]
