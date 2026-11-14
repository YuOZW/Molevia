from __future__ import annotations

"""GRRM17 input writer for the supported AFIR setup subset."""

from pathlib import Path
from typing import Iterable

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, GrrmOptions, Program, validate_calculation_input
from molecule_editor.core.grrm17_options import grrm17_option_line, normalize_grrm17_option


def _coordinates(coordinates: Iterable[Coordinate], *, parts: tuple[int, ...] = ()) -> list[str]:
    values = list(coordinates)
    if not values:
        return ["C      0.000000    0.000000    0.000000"]
    return [coordinate.gaussian_line() + (f" {int(parts[index])}" if parts else "") for index, coordinate in enumerate(values)]


def _atom_list(values: tuple[int, ...]) -> str:
    return ",".join(str(int(value)) for value in values)


def _coordinate_roles(
    coordinates: Iterable[Coordinate],
    *,
    parts: tuple[int, ...] = (),
    external_atoms: tuple[int, ...] = (),
    frozen_atoms: tuple[int, ...] = (),
) -> tuple[list[str], list[str], list[str]]:
    """Split GRRM's coordinate section into reaction, external, and frozen atoms.

    GRRM uses ``External Atoms`` and ``Frozen Atoms`` as coordinate-section
    headings; it does not accept an equals-sign list of atom numbers there.
    """

    external, frozen = set(external_atoms), set(frozen_atoms)
    normal_lines: list[str] = []
    external_lines: list[str] = []
    frozen_lines: list[str] = []
    for index, coordinate in enumerate(coordinates, 1):
        suffix = f" {int(parts[index - 1])}" if parts else ""
        line = coordinate.gaussian_line() + suffix
        if index in frozen:
            frozen_lines.append(line)
        elif index in external:
            external_lines.append(line)
        else:
            normal_lines.append(line)
    return normal_lines, external_lines, frozen_lines


def _needs_options(options: GrrmOptions) -> bool:
    return bool(options.add_interaction_enabled or options.job_type.upper().startswith("SC-AFIR") or options.job_type.upper() == "MC-AFIR" or options.no_bond_rearrange or options.sc_find_udc or options.max_path is not None or options.gau_memory_mw is not None or options.gau_processors is not None or options.gaussian_input_bottom or options.guided_options or options.verbatim_options or options.extra_options)


def _interaction_fragments(options: GrrmOptions) -> tuple[tuple[int, ...], ...]:
    if options.interaction_fragments:
        return tuple(fragment for fragment in options.interaction_fragments if fragment)
    return tuple(fragment for fragment in (options.mc_fragment_1, options.mc_fragment_2) if fragment)


def _option_lines(options: GrrmOptions) -> list[str]:
    if options.verbatim_options:
        return [line.rstrip() for line in options.verbatim_options if line.strip()]
    job = options.job_type.upper()
    lines: list[str] = []
    if job == "MC-AFIR":
        if options.n_fault is not None:
            lines.append(f"NFault={int(options.n_fault)}")
        if options.n_sample is not None:
            lines.append(f"NSample={int(options.n_sample)}")
    if options.gau_memory_mw is not None:
        lines.append(f"GauMem={int(options.gau_memory_mw)}")
    if options.gau_processors is not None:
        lines.append(f"GauProc={int(options.gau_processors)}")
    if options.add_interaction_enabled or job.startswith("SC-AFIR") or job == "MC-AFIR":
        lines.append("Add Interaction")
        fragments = _interaction_fragments(options)
        if job != "SC-AFIR" and fragments:
            lines.extend(f"Fragm.{index}={_atom_list(fragment)}" for index, fragment in enumerate(fragments, 1))
            lines.extend(pair.strip() for pair in options.interaction_pairs if pair.strip())
            if not options.interaction_pairs and len(fragments) >= 2:
                lines.append("1 2")
        elif job == "SC-AFIR" and options.target_atoms:
            lines.append(f"Target={_atom_list(options.target_atoms)}")
        gamma = f"GAMMA={float(options.gamma):g}"
        if options.gamma_set is not None:
            gamma += f" set {float(options.gamma_set):g}"
        lines.extend((gamma, "END"))
    if options.sc_find_udc:
        lines.append("SC=FindUDC")
    guided_keywords = {keyword.strip().casefold() for keyword, _value in options.guided_options}
    if options.no_bond_rearrange and "nobondrearrange" not in guided_keywords:
        lines.append("NoBondRearrange")
    if options.max_path is not None:
        lines.append(f"MaxPATH={int(options.max_path)}")
    emitted = {line.split("=", 1)[0].strip().casefold() for line in lines if line.strip()}
    for keyword, value in options.guided_options:
        normalized = normalize_grrm17_option(keyword, value)
        if normalized is None or normalized[0].casefold() in emitted:
            continue
        lines.append(grrm17_option_line(*normalized))
        emitted.add(normalized[0].casefold())
    if options.gaussian_input_bottom:
        lines.append("GauInpB")
        lines.extend(line.rstrip() for line in options.gaussian_input_bottom if line.strip())
        lines.append("END")
    lines.extend(line.rstrip() for line in options.extra_options if line.strip())
    return lines


def grrm17_input_text(calc: CalculationInput, *, validate: bool = True) -> str:
    if calc.program != Program.GRRM17:
        raise ValueError("grrm17_input_text requires program=GRRM17")
    if validate:
        result = validate_calculation_input(calc)
        if result.has_errors:
            raise ValueError(result.user_summary())
    if len(calc.steps) != 1:
        raise ValueError("GRRM17 input generation currently supports one job step")
    options = calc.first_step.grrm_options
    lines: list[str] = []
    if options.infile.strip():
        lines.append(f"%infile={options.infile.strip()}")
    if options.external_link.strip():
        lines.append(f"%link={options.external_link.strip()}")
    if lines:
        lines.append("")
    route = f"# {options.route_text.strip()}" if options.route_text.strip() else f"# {options.job_type.strip()}/{options.method.strip()}/{options.basis.strip()}"
    if not options.route_text.strip() and options.route_suffix.strip():
        route += f" {options.route_suffix.strip()}"
    lines.extend((route, "", f"{int(calc.charge)} {int(calc.multiplicity)}"))
    job = options.job_type.upper()
    parts = options.mc_part_numbers if job == "MC-AFIR" else ()
    normal, external, frozen = _coordinate_roles(calc.coordinates, parts=parts, external_atoms=options.external_atoms, frozen_atoms=options.frozen_atoms)
    lines.extend(normal)
    # In double-ended calculations, GRRM requires the external atoms to be
    # included in the Reactant coordinates and Frozen Atoms only after them.
    if external and job not in {"DS-AFIR", "2PSHS", "SCW"}:
        lines.append("External Atoms")
        lines.extend(external)
    if options.product_coordinates:
        lines.append("Product")
        lines.extend(_coordinates(options.product_coordinates))
    if job in {"DS-AFIR", "2PSHS", "SCW"}:
        lines.append("Reactant")
        lines.extend(_coordinates(options.reactant_coordinates))
    if frozen:
        lines.append("Frozen Atoms")
        lines.extend(frozen)
    if _needs_options(options):
        lines.append("Options")
        lines.extend(_option_lines(options))
    return "\n".join(lines).rstrip() + "\n"


def grrm17_run_command(calc: CalculationInput, *, input_name: str | None = None, parallel_runs: int | None = None, shutdown_seconds: int | None = None) -> str:
    """Return a copyable GRRM17p command; execution remains user-managed."""

    if calc.program != Program.GRRM17:
        raise ValueError("grrm17_run_command requires program=GRRM17")
    parts = ["GRRM17p", Path(input_name or f"{calc.title}.com").stem]
    if parallel_runs is not None and int(parallel_runs) > 0:
        parts.append(f"-p{int(parallel_runs)}")
    if shutdown_seconds is not None and int(shutdown_seconds) > 0:
        parts.append(f"-s{int(shutdown_seconds)}")
    return " ".join(parts)


def write_grrm17_input(calc: CalculationInput, path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(grrm17_input_text(calc), encoding="utf-8")
    return output
