from __future__ import annotations

"""Qt-free program selection models for calculation setup tabs."""

from dataclasses import dataclass

from molecule_editor.core.program_registry import official_programs, program_registry


@dataclass(frozen=True)
class ProgramTabSpec:
    program_id: str
    display_name: str
    tab_label: str
    can_write_input: bool
    can_run_local: bool
    can_run_remote: bool
    input_writer_id: str


def official_program_tab_specs() -> tuple[ProgramTabSpec, ...]:
    specs: list[ProgramTabSpec] = []
    for cap in official_programs():
        if not cap.can_write_input:
            continue
        specs.append(
            ProgramTabSpec(
                program_id=cap.program_id,
                display_name=cap.display_name,
                tab_label=cap.display_name,
                can_write_input=cap.can_write_input,
                can_run_local=cap.can_run_local,
                can_run_remote=cap.can_run_remote,
                input_writer_id=cap.input_writer_id,
            )
        )
    return tuple(specs)


def supported_program_display_names() -> tuple[str, ...]:
    return tuple(spec.display_name for spec in official_program_tab_specs())


def program_id_from_display_name(display_name: str) -> str:
    registry = program_registry()
    text = (display_name or "").strip().lower()
    for cap in registry.values():
        if cap.display_name.lower() == text:
            return cap.program_id
    return text
