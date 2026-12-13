"""Recover editable calculation-setup settings from loaded documents.

Readers keep only JSON-compatible metadata.  This module turns that metadata
into the same settings shape used by calculation profiles, without importing
Qt or depending on a particular file-open workflow.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from enum import Enum
from pathlib import Path
import re
from typing import Any

from molecule_editor.core.calculation_input import (
    CalculationInput,
    GaussianOptions,
    GrrmOptions,
    JobStep,
    JobType,
    Link0Options,
    ModRedundantBlock,
    Program,
    TDOptions,
    coordinates_from_molecule,
)
from molecule_editor.core.calculation_templates import calculation_input_from_settings
from molecule_editor.core.models import Molecule


SETUP_METADATA_KEY = "calculation_setup"
SETUP_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class CalculationInputImportResult:
    calculation_input: CalculationInput
    source_kind: str
    fidelity: str
    warnings: tuple[str, ...] = ()
    unparsed_lines: tuple[str, ...] = ()

    @property
    def is_available(self) -> bool:
        return bool(self.calculation_input.coordinates)


def _json_ready(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    return value


def calculation_input_settings(calc: CalculationInput) -> dict[str, Any]:
    """Return the profile-compatible JSON representation of ``calc``."""
    return _json_ready(asdict(calc))


def attach_calculation_setup(
    molecule: Molecule,
    result: CalculationInputImportResult,
) -> Molecule:
    molecule.metadata[SETUP_METADATA_KEY] = {
        "schema_version": SETUP_SCHEMA_VERSION,
        "settings": calculation_input_settings(result.calculation_input),
        "source_kind": result.source_kind,
        "fidelity": result.fidelity,
        "warnings": list(result.warnings),
        "unparsed_lines": list(result.unparsed_lines),
    }
    return molecule


def _job_type_from_gaussian_route(route: str) -> JobType:
    upper = route.upper()
    if re.search(r"\bOPT\s*=\s*(?:\([^)]*\bMODREDUNDANT\b[^)]*\)|MODREDUNDANT\b)", upper):
        return JobType.SCAN
    if "IRC" in upper:
        return JobType.IRC
    if "TD" in upper:
        return JobType.TD
    if "NMR" in upper:
        return JobType.NMR
    if "SCAN" in upper:
        return JobType.SCAN
    if "OPT" in upper and "FREQ" in upper:
        return JobType.OPT_FREQ
    if "FREQ" in upper:
        return JobType.FREQUENCY
    if "OPT" in upper:
        return JobType.OPTIMIZATION
    return JobType.ENERGY


def _gaussian_options_from_route(route: str, link0: dict[str, str] | None = None) -> tuple[GaussianOptions, tuple[str, ...]]:
    clean = " ".join(str(route or "").replace("\n", " ").split())
    tokens = clean.lstrip("#").split()
    method = "B3LYP"
    basis = "6-31G(d)"
    residual: list[str] = []
    opt_option = ""
    freq_option = ""
    td = TDOptions()
    irc_direction = "Forward"
    irc_maxpoints = 50
    for token in tokens:
        normalized = token.strip()
        if not normalized or normalized.lower() in {"p", "n", "t"}:
            continue
        if "/" in normalized and method == "B3LYP":
            maybe_method, maybe_basis = normalized.split("/", 1)
            if maybe_method and maybe_basis:
                method, basis = maybe_method, maybe_basis
                continue
        upper = normalized.upper()
        if upper in {"SP", "OPT", "FREQ", "TD", "NMR", "IRC"}:
            # Job type is represented separately and emitted by route_section.
            continue
        match = re.fullmatch(r"OPT\s*=\s*(?:\((.*)\)|(.*))", normalized, re.I)
        if match:
            value = (match.group(1) or match.group(2) or "").strip()
            supported = {"LOOSE", "TIGHT", "VERYTIGHT", "CALCFC", "CALCALL", "TS", "QST2", "QST3"}
            if value.upper() in supported:
                opt_option = value
                continue
            if "MODREDUNDANT" in value.upper():
                supported_options = [part for part in value.strip("()").split(",") if part.upper() in supported]
                if len(supported_options) == 1:
                    opt_option = supported_options[0]
                continue
        match = re.fullmatch(r"FREQ\s*=\s*(?:\((.*)\)|(.*))", normalized, re.I)
        if match:
            value = (match.group(1) or match.group(2) or "").strip()
            if value.upper() in {"NORAMAN", "RAMAN", "ANHARMONIC"}:
                freq_option = value
                continue
        match = re.fullmatch(r"TD\s*=\s*\((.*)\)", normalized, re.I)
        if match:
            values = [part.strip() for part in match.group(1).split(",") if part.strip()]
            nstates, root = 10, 1
            spin = ""
            for value in values:
                if value.upper().startswith("NSTATES="):
                    try: nstates = int(value.split("=", 1)[1])
                    except ValueError: pass
                elif value.upper().startswith("ROOT="):
                    try: root = int(value.split("=", 1)[1])
                    except ValueError: pass
                elif value.casefold() in {"singlets", "triplets"}:
                    spin = value.title()
            td = TDOptions(enabled=True, nstates=nstates, root=root, spin=spin)
            continue
        match = re.fullmatch(r"IRC\s*=\s*\((.*)\)", normalized, re.I)
        if match:
            for value in (part.strip() for part in match.group(1).split(",")):
                if value.casefold() in {"forward", "reverse"}:
                    irc_direction = value.title()
                elif value.upper().startswith("MAXPOINTS="):
                    try: irc_maxpoints = int(value.split("=", 1)[1])
                    except ValueError: pass
            continue
        residual.append(normalized)
    values = link0 or {}
    memory = 8
    memory_match = re.search(r"(\d+(?:\.\d+)?)\s*(GB|MB|MW)?", values.get("mem", ""), re.I)
    if memory_match:
        magnitude = float(memory_match.group(1))
        unit = (memory_match.group(2) or "GB").upper()
        memory = max(1, int(round(magnitude / 1024))) if unit == "MB" else max(1, int(round(magnitude)))
    processors = int(values.get("nprocshared", values.get("nproc", "4")) or 4)
    options = GaussianOptions(
        method=method,
        basis=basis,
        link0=Link0Options(
            chk=values.get("chk", ""), oldchk=values.get("oldchk", ""), rwf=values.get("rwf", ""),
            nprocshared=processors, memory_gb=memory,
        ),
        opt_option=opt_option,
        freq_option=freq_option,
        td=td,
        irc_direction=irc_direction,
        irc_maxpoints=irc_maxpoints,
        extra_keywords=tuple(residual),
    )
    return options, tuple(residual)


def _parse_gaussian_input_text(text: str, molecule: Molecule) -> CalculationInputImportResult:
    sections = re.split(r"(?im)^\s*--Link1--\s*$", text)
    fallback_title = molecule.name.rsplit(".", 1)[0] or "molecule"
    title = fallback_title
    charge, multiplicity = 0, 1
    steps: list[JobStep] = []
    unparsed: list[str] = []
    for step_index, section in enumerate(sections):
        lines = section.splitlines()
        link0: dict[str, str] = {}
        route_lines: list[str] = []
        route_index = -1
        for index, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("%") and "=" in stripped and route_index < 0:
                key, value = stripped[1:].split("=", 1)
                link0[key.strip().lower()] = value.strip()
            if stripped.startswith("#"):
                route_index = index
                route_lines.append(stripped)
                for continuation in lines[index + 1 :]:
                    if not continuation.strip():
                        break
                    route_lines.append(continuation.strip())
                break
        if route_index < 0:
            continue
        route = " ".join(route_lines)
        tail = lines[route_index + len(route_lines) :]
        nonempty = [line.strip() for line in tail if line.strip()]
        step_title = nonempty[0] if nonempty else (title if step_index else fallback_title)
        if not steps:
            title = step_title or fallback_title
        for line in tail:
            fields = line.split()
            if len(fields) == 2:
                try:
                    parsed_charge, parsed_multiplicity = int(fields[0]), int(fields[1])
                    if not steps:
                        charge, multiplicity = parsed_charge, parsed_multiplicity
                    break
                except ValueError:
                    continue
        options, residual = _gaussian_options_from_route(route, link0)
        modredundant_lines = _gaussian_modredundant_lines(lines)
        if modredundant_lines:
            options = replace(options, modredundant=ModRedundantBlock.from_text("\n".join(modredundant_lines)))
        unparsed.extend(residual)
        step_suffix = ""
        prefix = f"{title} - "
        if len(steps) and step_title.startswith(prefix):
            step_suffix = step_title[len(prefix) :]
        elif len(steps) and step_title != title:
            step_suffix = step_title
        steps.append(JobStep(
            job_type=_job_type_from_gaussian_route(route),
            title_suffix=step_suffix,
            gaussian_options=options,
        ))
    if not steps:
        options, residual = _gaussian_options_from_route("")
        steps.append(JobStep(gaussian_options=options))
        unparsed.extend(residual)
    calc = CalculationInput(
        program=Program.GAUSSIAN, title=title, charge=charge, multiplicity=multiplicity,
        coordinates=coordinates_from_molecule(molecule),
        steps=tuple(steps),
    )
    return CalculationInputImportResult(calc, "input", "exact", (), tuple(unparsed))


def _gaussian_modredundant_lines(lines: list[str]) -> list[str]:
    charge_index = next(
        (index for index, line in enumerate(lines) if re.match(r"^\s*[-+]?\d+\s+\d+\s*$", line)),
        -1,
    )
    if charge_index < 0:
        return []
    cursor = charge_index + 1
    while cursor < len(lines) and lines[cursor].strip():
        cursor += 1
    while cursor < len(lines) and not lines[cursor].strip():
        cursor += 1
    collected: list[str] = []
    pattern = re.compile(r"^\s*[BADL]\s+\d+(?:\s+\d+){1,3}(?:\s+[A-Z])?(?:\s+.*)?$", re.I)
    while cursor < len(lines) and lines[cursor].strip():
        line = lines[cursor].strip()
        if not pattern.match(line):
            return []
        collected.append(line)
        cursor += 1
    return collected


def _gaussian_log_result(molecule: Molecule) -> CalculationInputImportResult | None:
    metadata = molecule.metadata
    route = str(metadata.get("route_text") or "")
    charge_text = str(metadata.get("charge_multiplicity") or "")
    if not route and not charge_text:
        return None
    match = re.search(r"Charge\s*=\s*([-+]?\d+)\s+Multiplicity\s*=\s*(\d+)", charge_text, re.I)
    charge, multiplicity = (int(match.group(1)), int(match.group(2))) if match else (0, 1)
    options, residual = _gaussian_options_from_route(route)
    calc = CalculationInput(
        program=Program.GAUSSIAN, title=molecule.name, charge=charge, multiplicity=multiplicity,
        coordinates=coordinates_from_molecule(molecule),
        steps=(JobStep(job_type=_job_type_from_gaussian_route(route), gaussian_options=options),),
    )
    warning = "ログに含まれない入力設定は復元できません。"
    return CalculationInputImportResult(calc, "result", "partial", (warning,), residual)


def _grrm_input_result(molecule: Molecule) -> CalculationInputImportResult | None:
    data = molecule.metadata.get("grrm17_input")
    if not isinstance(data, dict):
        return None
    integer_tuple = lambda name: tuple(int(value) for value in (data.get(name, ()) or ()))
    guided = tuple((str(pair[0]), str(pair[1])) for pair in (data.get("guided_options", ()) or ()) if isinstance(pair, (list, tuple)) and len(pair) == 2)
    from molecule_editor.core.calculation_input import Coordinate
    product = tuple(Coordinate(str(row[0]), float(row[1]), float(row[2]), float(row[3])) for row in (data.get("product_coordinates", ()) or ()) if isinstance(row, (list, tuple)) and len(row) >= 4)
    reactant = tuple(Coordinate(str(row[0]), float(row[1]), float(row[2]), float(row[3])) for row in (data.get("reactant_coordinates", ()) or ()) if isinstance(row, (list, tuple)) and len(row) >= 4)
    options = GrrmOptions(
        job_type=str(data.get("job_type") or "SC-AFIR"), method=str(data.get("method") or "B3LYP"),
        basis=str(data.get("basis") or "6-31G(d)"), route_suffix=str(data.get("route_suffix") or ""), route_text=str(data.get("route_text") or ""), gamma=float(data.get("gamma", 1000.0)), gamma_set=None if data.get("gamma_set") is None else float(data.get("gamma_set")), add_interaction_enabled=bool(data.get("add_interaction_enabled", False)),
        target_atoms=integer_tuple("target_atoms"), mc_part_numbers=integer_tuple("mc_part_numbers"),
        mc_fragment_1=integer_tuple("mc_fragment_1"), mc_fragment_2=integer_tuple("mc_fragment_2"), interaction_fragments=tuple(tuple(int(atom) for atom in fragment) for fragment in (data.get("interaction_fragments", ()) or ()) if isinstance(fragment, (list, tuple))), interaction_pairs=tuple(str(value) for value in (data.get("interaction_pairs", ()) or ())),
        n_fault=None if data.get("n_fault") is None else int(data.get("n_fault")),
        n_sample=None if data.get("n_sample") is None else int(data.get("n_sample")),
        sc_find_udc=bool(data.get("sc_find_udc", False)), no_bond_rearrange=bool(data.get("no_bond_rearrange", False)),
        max_path=None if data.get("max_path") is None else int(data.get("max_path")),
        infile=str(data.get("infile") or ""), external_link=str(data.get("external_link") or ""),
        gau_memory_mw=None if data.get("gau_memory_mw") is None else int(data.get("gau_memory_mw")),
        gau_processors=None if data.get("gau_processors") is None else int(data.get("gau_processors")),
        gaussian_input_bottom=tuple(str(line) for line in data.get("gaussian_input_bottom", ()) or ()),
        guided_options=guided, verbatim_options=tuple(str(line) for line in data.get("verbatim_options", ()) or ()), extra_options=tuple(str(line) for line in data.get("extra_options", data.get("options", ())) or ()),
        external_atoms=integer_tuple("external_atoms"), frozen_atoms=integer_tuple("frozen_atoms"), product_coordinates=product, reactant_coordinates=reactant,
    )
    calc = CalculationInput(
        program=Program.GRRM17, title=molecule.name.rsplit(".", 1)[0],
        charge=int(data.get("charge") or 0), multiplicity=int(data.get("multiplicity") or 1),
        coordinates=coordinates_from_molecule(molecule),
        steps=(JobStep(job_type=JobType.ENERGY, grrm_options=options),),
    )
    return CalculationInputImportResult(calc, "input", "exact", (), options.extra_options)


def _grrm_log_result(molecule: Molecule) -> CalculationInputImportResult | None:
    data = molecule.metadata.get("grrm17")
    if not isinstance(data, dict):
        return None
    job = str(data.get("job_type") or "GRRM17")
    calc = CalculationInput(
        program=Program.GRRM17, title=molecule.name,
        coordinates=coordinates_from_molecule(molecule),
        steps=(JobStep(job_type=JobType.ENERGY, grrm_options=GrrmOptions(job_type=job)),),
    )
    return CalculationInputImportResult(calc, "result", "partial", ("単一のGRRMログからは元のOptions全体を復元できません。",))


def calculation_input_import_from_molecule(molecule: Molecule | None) -> CalculationInputImportResult | None:
    if molecule is None:
        return None
    stored = molecule.metadata.get(SETUP_METADATA_KEY)
    if isinstance(stored, dict) and isinstance(stored.get("settings"), dict):
        calc = calculation_input_from_settings(
            stored["settings"], coordinates=coordinates_from_molecule(molecule), title=molecule.name,
        )
        return CalculationInputImportResult(
            calc, str(stored.get("source_kind") or "input"), str(stored.get("fidelity") or "partial"),
            tuple(str(item) for item in stored.get("warnings", ()) or ()),
            tuple(str(item) for item in stored.get("unparsed_lines", ()) or ()),
        )
    source = str(molecule.source_format or "").lower()
    if source == "grrm17_input":
        return _grrm_input_result(molecule)
    if source == "grrm17_log":
        return _grrm_log_result(molecule)
    if source == "gaussian_log":
        return _gaussian_log_result(molecule)
    if source == "gaussian_input" and molecule.path:
        try:
            text = Path(molecule.path).read_text(encoding="utf-8", errors="replace")
            return _parse_gaussian_input_text(text, molecule)
        except OSError:
            return None
    return None


def attach_calculation_setup_if_available(molecule: Molecule) -> Molecule:
    if SETUP_METADATA_KEY not in molecule.metadata:
        result = calculation_input_import_from_molecule(molecule)
        if result is not None:
            attach_calculation_setup(molecule, result)
    return molecule


__all__ = [
    "CalculationInputImportResult", "SETUP_METADATA_KEY", "attach_calculation_setup",
    "attach_calculation_setup_if_available", "calculation_input_import_from_molecule",
    "calculation_input_settings",
]
