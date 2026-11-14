from __future__ import annotations

"""Central registry of calculation programs targeted by Molevia.

The revised roadmap makes Gaussian, xTB, PSI4, and LAMMPS first-class targets.
Existing ORCA/Molden readers remain available, but are explicitly labelled as
maintenance-only/interchange so future UI and remote-job code can avoid spending
new feature budget on them.
"""

from pathlib import Path
from typing import Iterable, Mapping, Sequence

from molecule_editor.core.program_capabilities import (
    ProgramCapabilities,
    ProgramSupportLevel,
    normalize_extension,
    normalize_extensions,
)

OFFICIAL_PROGRAM_IDS = ("gaussian", "grrm17", "xtb", "psi4", "lammps")

_PROGRAM_ALIASES: Mapping[str, str] = {
    "gaussian": "gaussian",
    "gauss": "gaussian",
    "g16": "gaussian",
    "g09": "gaussian",
    "gaussian log/out": "gaussian",
    "gaussian fchk": "gaussian",
    "grrm17": "grrm17",
    "grrm": "grrm17",
    "cube": "cube",
    "cubegen": "cube",
    "fchk": "gaussian",
    "fch": "gaussian",
    "xtb": "xtb",
    "x-tb": "xtb",
    "gfn2-xtb": "xtb",
    "psi4": "psi4",
    "psi": "psi4",
    "lammps": "lammps",
    "lmp": "lammps",
    "molden": "molden",
    "mold": "molden",
    "orca": "orca",
    "orca_output": "orca",
    "orca output": "orca",
    "molpro": "molpro",
    "q-chem": "qchem",
    "qchem": "qchem",
    "q chem": "qchem",
    "cp2k": "cp2k",
    "quickstep": "cp2k",
    "adf": "adf",
    "ams": "ams",
    "turbomole": "turbomole",
    "vasp": "vasp",
    "wfn": "wfn",
    "wfx": "wfx",
}

_SOURCE_FORMAT_TO_PROGRAM: Mapping[str, str] = {
    "gaussian_log": "gaussian",
    "grrm17_log": "grrm17",
    "gaussian_fchk": "gaussian",
    "cube": "cube",
    "molden": "molden",
    "orca_output": "orca",
    "xtb_result": "xtb",
    "psi4_output": "psi4",
    "qchem_output": "qchem",
    "cp2k_output": "cp2k",
    "lammps_log": "lammps",
    "lammps_dump": "lammps",
}


def _cap(
    program_id: str,
    display_name: str,
    support_level: ProgramSupportLevel,
    *,
    description: str = "",
    can_write_input: bool = False,
    can_read_results: bool = False,
    can_run_local: bool = False,
    can_run_remote: bool = False,
    supports_trajectory: bool = False,
    supports_orbitals: bool = False,
    supports_cube: bool = False,
    supports_surface: bool = False,
    supports_charge_multiplicity: bool = False,
    supports_periodic: bool = False,
    input_extensions: Sequence[str] = (),
    output_extensions: Sequence[str] = (),
    auxiliary_extensions: Sequence[str] = (),
    input_writer_id: str = "",
    result_reader_id: str = "",
    remote_template_id: str = "",
    priority: int = 100,
    notes: Sequence[str] = (),
) -> ProgramCapabilities:
    return ProgramCapabilities(
        program_id=program_id,
        display_name=display_name,
        support_level=support_level,
        description=description,
        can_write_input=can_write_input,
        can_read_results=can_read_results,
        can_run_local=can_run_local,
        can_run_remote=can_run_remote,
        supports_trajectory=supports_trajectory,
        supports_orbitals=supports_orbitals,
        supports_cube=supports_cube,
        supports_surface=supports_surface,
        supports_charge_multiplicity=supports_charge_multiplicity,
        supports_periodic=supports_periodic,
        input_extensions=normalize_extensions(input_extensions),
        output_extensions=normalize_extensions(output_extensions),
        auxiliary_extensions=normalize_extensions(auxiliary_extensions),
        input_writer_id=input_writer_id,
        result_reader_id=result_reader_id,
        remote_template_id=remote_template_id,
        priority=priority,
        notes=tuple(notes),
    )


def default_program_registry() -> dict[str, ProgramCapabilities]:
    entries = [
        _cap(
            "gaussian",
            "Gaussian",
            ProgramSupportLevel.OFFICIAL,
            description="Gaussian input/results with remote-job execution as the standard Molevia workflow.",
            can_write_input=True,
            can_read_results=True,
            can_run_local=False,
            can_run_remote=True,
            supports_orbitals=True,
            supports_cube=True,
            supports_surface=True,
            supports_charge_multiplicity=True,
            input_extensions=(".gjf", ".com"),
            output_extensions=(".log", ".out", ".fchk", ".fch", ".cube", ".cub"),
            auxiliary_extensions=(".chk",),
            input_writer_id="gaussian_input_writer",
            result_reader_id="gaussian_log_or_fchk_or_cube",
            remote_template_id="gaussian_remote",
            priority=10,
            notes=("Local Gaussian execution is not the default target under the revised policy.",),
        ),
        _cap(
            "grrm17",
            "GRRM17",
            ProgramSupportLevel.OFFICIAL,
            description="GRRM17 input generation and single-file result reading.",
            can_write_input=True,
            can_read_results=True,
            supports_trajectory=True,
            supports_charge_multiplicity=True,
            input_extensions=(".com",),
            output_extensions=(".log", ".out"),
            input_writer_id="grrm17_input_writer",
            result_reader_id="grrm17_reader",
            priority=15,
            notes=("Reads only the selected GRRM17 file; a valid GRRM17 license and external QM backend are required for execution.",),
        ),
        _cap(
            "xtb",
            "xTB",
            ProgramSupportLevel.OFFICIAL,
            description="Semiempirical calculation input and result workflows, local or remote.",
            can_write_input=True,
            can_read_results=True,
            can_run_local=True,
            can_run_remote=True,
            supports_trajectory=True,
            supports_charge_multiplicity=True,
            input_extensions=(".xyz", ".inp"),
            output_extensions=(".out", ".log", ".xtbopt", ".trj", ".charges", ".wbo"),
            input_writer_id="xtb_input_writer",
            result_reader_id="xtb_results_reader",
            remote_template_id="xtb_remote",
            priority=20,
        ),
        _cap(
            "psi4",
            "PSI4",
            ProgramSupportLevel.OFFICIAL,
            description="PSI4 input and output workflows planned as a first-class target.",
            can_write_input=True,
            can_read_results=True,
            can_run_local=True,
            can_run_remote=True,
            supports_orbitals=True,
            supports_cube=True,
            supports_surface=True,
            supports_charge_multiplicity=True,
            input_extensions=(".dat", ".psi4", ".in"),
            output_extensions=(".out", ".log", ".molden", ".cube"),
            input_writer_id="psi4_input_writer",
            result_reader_id="psi4_output_reader",
            remote_template_id="psi4_remote",
            priority=30,
            notes=("Writer/reader implementation is scheduled for stage 15-16.",),
        ),
        _cap(
            "lammps",
            "LAMMPS",
            ProgramSupportLevel.OFFICIAL,
            description="LAMMPS input, log, and trajectory workflows for MD/trajectory viewing.",
            can_write_input=True,
            can_read_results=True,
            can_run_local=True,
            can_run_remote=True,
            supports_trajectory=True,
            supports_periodic=True,
            input_extensions=(".lmp", ".in", ".data"),
            output_extensions=(".log", ".dump", ".lammpstrj"),
            input_writer_id="lammps_input_writer",
            result_reader_id="lammps_log_or_dump_reader",
            remote_template_id="lammps_remote",
            priority=40,
            notes=("Force-field assignment remains explicit/metadata driven until later stages.",),
        ),
        _cap(
            "cube",
            "Gaussian Cube",
            ProgramSupportLevel.INTERCHANGE,
            description="Scalar volumetric interchange format used by Gaussian, PSI4, and other tools.",
            can_write_input=False,
            can_read_results=True,
            supports_cube=True,
            supports_surface=True,
            output_extensions=(".cube", ".cub"),
            result_reader_id="cube_reader",
            priority=50,
        ),
        _cap(
            "molden",
            "Molden",
            ProgramSupportLevel.INTERCHANGE,
            description="Interchange/legacy reader for orbitals, frequencies, and structures.",
            can_read_results=True,
            supports_orbitals=True,
            input_extensions=(),
            output_extensions=(".molden", ".mold"),
            result_reader_id="molden_reader",
            priority=80,
            notes=("Kept as an interchange format, not a new primary program target.",),
        ),
        _cap(
            "orca",
            "ORCA",
            ProgramSupportLevel.MAINTENANCE_ONLY,
            description="Existing ORCA reader is retained, but new feature work is not prioritized.",
            can_read_results=True,
            output_extensions=(".out", ".log"),
            result_reader_id="orca_output_reader",
            priority=90,
            notes=("Maintenance-only under the revised policy.",),
        ),
        _cap(
            "qchem",
            "Q-Chem",
            ProgramSupportLevel.MAINTENANCE_ONLY,
            description="Foundation reader for Q-Chem output summaries; full input/run workflow remains out of scope for this roadmap.",
            can_read_results=True,
            supports_orbitals=False,
            supports_charge_multiplicity=True,
            output_extensions=(".out", ".log"),
            result_reader_id="qchem_output_reader",
            priority=95,
            notes=("Reader foundation only in 1.1.87.",),
        ),
        _cap(
            "cp2k",
            "CP2K",
            ProgramSupportLevel.MAINTENANCE_ONLY,
            description="Foundation reader for CP2K/Quickstep output summaries and periodic calculation logs.",
            can_read_results=True,
            supports_periodic=True,
            supports_charge_multiplicity=False,
            output_extensions=(".out", ".log"),
            result_reader_id="cp2k_output_reader",
            priority=96,
            notes=("Reader foundation only in 1.1.87.",),
        ),
    ]
    for pid, label in [
        ("molpro", "Molpro"),
        ("adf", "ADF"),
        ("ams", "AMS"),
        ("turbomole", "Turbomole"),
        ("vasp", "VASP"),
        ("wfn", "WFN"),
        ("wfx", "WFX"),
    ]:
        entries.append(
            _cap(
                pid,
                label,
                ProgramSupportLevel.NOT_PLANNED,
                description=f"{label} support is explicitly out of scope for the current revised roadmap.",
                priority=200,
            )
        )
    return {entry.program_id: entry for entry in sorted(entries, key=lambda item: item.priority)}


_REGISTRY = default_program_registry()


def program_registry() -> Mapping[str, ProgramCapabilities]:
    return _REGISTRY


def normalize_program_id(value: object) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    text = text.replace("_", " ").replace("-", "-")
    compact = text.replace(" ", "")
    if text in _PROGRAM_ALIASES:
        return _PROGRAM_ALIASES[text]
    if compact in _PROGRAM_ALIASES:
        return _PROGRAM_ALIASES[compact]
    # Common display values from CalculationInput.Program.
    for program_id, cap in _REGISTRY.items():
        if text == cap.display_name.lower() or compact == cap.display_name.lower().replace(" ", ""):
            return program_id
    return compact


def get_program(value: object) -> ProgramCapabilities | None:
    return _REGISTRY.get(normalize_program_id(value))


def require_program(value: object) -> ProgramCapabilities:
    program = get_program(value)
    if program is None:
        raise KeyError(f"Unknown Molevia program id: {value!r}")
    return program


def official_programs() -> tuple[ProgramCapabilities, ...]:
    return tuple(cap for cap in _REGISTRY.values() if cap.is_official)


def maintenance_programs() -> tuple[ProgramCapabilities, ...]:
    return tuple(cap for cap in _REGISTRY.values() if cap.is_maintenance_only)


def interchange_programs() -> tuple[ProgramCapabilities, ...]:
    return tuple(cap for cap in _REGISTRY.values() if cap.is_interchange)


def not_planned_programs() -> tuple[ProgramCapabilities, ...]:
    return tuple(cap for cap in _REGISTRY.values() if cap.is_not_planned)


def programs_by_capability(attribute: str) -> tuple[ProgramCapabilities, ...]:
    return tuple(cap for cap in _REGISTRY.values() if bool(getattr(cap, attribute, False)))


def source_format_to_program_id(source_format: object) -> str:
    return _SOURCE_FORMAT_TO_PROGRAM.get(str(source_format or "").strip().lower(), "")


def calculation_source_formats() -> tuple[str, ...]:
    return tuple(_SOURCE_FORMAT_TO_PROGRAM.keys())


def metadata_program_id(metadata: Mapping[str, object] | None) -> str:
    if not metadata:
        return ""
    for key in ("program_id", "program", "job_type"):
        value = metadata.get(key)
        pid = normalize_program_id(value)
        if pid in _REGISTRY:
            return pid
    overview = metadata.get("calculation_overview")
    if isinstance(overview, Mapping):
        pid = normalize_program_id(overview.get("program"))
        if pid in _REGISTRY:
            return pid
    result = metadata.get("calculation_result")
    if isinstance(result, Mapping):
        pid = normalize_program_id(result.get("program_id") or result.get("program"))
        if pid in _REGISTRY:
            return pid
    return ""


def program_for_path(path: str | Path, *, include_maintenance: bool = True) -> tuple[ProgramCapabilities, ...]:
    suffix = normalize_extension(Path(path).suffix)
    if not suffix:
        return ()
    matches = [cap for cap in _REGISTRY.values() if cap.has_extension(suffix)]
    if not include_maintenance:
        matches = [cap for cap in matches if cap.is_official or cap.is_interchange]
    return tuple(matches)


def file_filter_for_programs(programs: Iterable[ProgramCapabilities], *, include_input: bool = True, include_output: bool = True) -> str:
    parts: list[str] = []
    seen_exts: list[str] = []
    for cap in programs:
        exts: list[str] = []
        if include_input:
            exts.extend(cap.input_extensions)
        if include_output:
            exts.extend(cap.output_extensions)
        exts.extend(cap.auxiliary_extensions)
        exts = list(dict.fromkeys(exts))
        if not exts:
            continue
        seen_exts.extend(exts)
        patterns = " ".join(f"*{ext}" for ext in exts)
        parts.append(f"{cap.display_name} ({patterns})")
    all_patterns = " ".join(f"*{ext}" for ext in dict.fromkeys(seen_exts))
    if all_patterns:
        parts.insert(0, f"Molevia registered program files ({all_patterns})")
    parts.append("All files (*.*)")
    return ";;".join(parts)


def official_program_file_filter(*, include_input: bool = True, include_output: bool = True) -> str:
    return file_filter_for_programs(official_programs(), include_input=include_input, include_output=include_output)


def support_matrix_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for cap in _REGISTRY.values():
        rows.append(
            {
                "program_id": cap.program_id,
                "display_name": cap.display_name,
                "support_level": cap.support_level.value,
                "can_write_input": cap.can_write_input,
                "can_read_results": cap.can_read_results,
                "can_run_local": cap.can_run_local,
                "can_run_remote": cap.can_run_remote,
                "input_extensions": list(cap.input_extensions),
                "output_extensions": list(cap.output_extensions),
                "maintenance_only": cap.is_maintenance_only,
                "not_planned": cap.is_not_planned,
            }
        )
    return rows
