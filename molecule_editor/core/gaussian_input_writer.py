from __future__ import annotations

"""Gaussian input writer backed by calculation_input dataclasses."""

from pathlib import Path
from typing import Iterable

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, GaussianOptions, Program, validate_calculation_input
from molecule_editor.core.gaussian_keywords import route_section




def uses_geometry_check(options: GaussianOptions) -> bool:
    for keyword in options.extra_keywords:
        text = str(keyword).strip().lower()
        if text.startswith("geom=check") or text.startswith("geom=(check") or text.startswith("geom=allcheck"):
            return True
    return False

def coordinate_lines(coordinates: Iterable[Coordinate]) -> list[str]:
    coords = list(coordinates)
    if not coords:
        return ["C      0.000000    0.000000    0.000000"]
    return [coord.gaussian_line() for coord in coords]


def link0_lines(calc: CalculationInput, *, step_index: int = 0) -> list[str]:
    step = calc.steps[step_index]
    options = step.gaussian_options
    link0 = options.link0
    chk_name = link0.chk.strip() or f"{calc.title}.chk"
    if chk_name and not chk_name.lower().endswith(".chk"):
        chk_name += ".chk"
    lines = [f"%chk={chk_name}"]
    if link0.oldchk.strip():
        lines.append(f"%oldchk={link0.oldchk.strip()}")
    if link0.rwf.strip():
        lines.append(f"%rwf={link0.rwf.strip()}")
    lines.extend([f"%nprocshared={int(link0.nprocshared)}", f"%mem={int(link0.memory_gb)}GB"])
    return lines


def gaussian_input_text(calc: CalculationInput, *, validate: bool = True) -> str:
    if calc.program != Program.GAUSSIAN:
        raise ValueError("gaussian_input_text requires program=Gaussian")
    if validate:
        result = validate_calculation_input(calc)
        if result.has_errors:
            raise ValueError(result.user_summary())

    chunks: list[str] = []
    for index, step in enumerate(calc.steps):
        options = step.gaussian_options
        title = calc.title if not step.title_suffix else f"{calc.title} - {step.title_suffix}"
        lines = [
            *link0_lines(calc, step_index=index),
            route_section(step.job_type, options),
            "",
            title,
            "",
            f"{int(calc.charge)} {int(calc.multiplicity)}",
        ]
        if not uses_geometry_check(options):
            lines.extend(coordinate_lines(calc.coordinates))
        lines.append("")
        if options.modredundant.lines:
            lines.extend(options.modredundant.lines)
            lines.append("")
        if options.additional_input:
            lines.extend(line.rstrip() for line in options.additional_input)
            lines.append("")
        chunks.append("\n".join(lines).rstrip() + "\n")
    return "\n--Link1--\n".join(chunks) if len(chunks) > 1 else chunks[0]


def write_gaussian_input(calc: CalculationInput, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(gaussian_input_text(calc), encoding="utf-8")
    return path
