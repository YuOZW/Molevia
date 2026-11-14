from __future__ import annotations

"""Program capability model for calculation workflow routing.

This module intentionally contains only small dataclasses/enums and no parser or
GUI imports.  The registry in :mod:`molecule_editor.core.program_registry` uses
these types to describe which computational programs are first-class Molevia
targets, which legacy/interchange readers should be kept, and which programs are
explicitly out of scope under the revised remote-job policy.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Tuple


class ProgramSupportLevel(str, Enum):
    """How strongly Molevia intends to support a program."""

    OFFICIAL = "official"
    MAINTENANCE_ONLY = "maintenance_only"
    INTERCHANGE = "interchange"
    NOT_PLANNED = "not_planned"


@dataclass(frozen=True)
class ProgramCapabilities:
    """Static capability declaration for one external program or format.

    ``program_id`` is the stable lower-case key used by metadata, input writers,
    result readers, remote-job profiles, and GUI filters.  Display names are kept
    separate so labels can change without breaking stored project metadata.
    """

    program_id: str
    display_name: str
    support_level: ProgramSupportLevel
    description: str = ""
    can_write_input: bool = False
    can_read_results: bool = False
    can_run_local: bool = False
    can_run_remote: bool = False
    supports_trajectory: bool = False
    supports_orbitals: bool = False
    supports_cube: bool = False
    supports_surface: bool = False
    supports_charge_multiplicity: bool = False
    supports_periodic: bool = False
    input_extensions: Tuple[str, ...] = ()
    output_extensions: Tuple[str, ...] = ()
    auxiliary_extensions: Tuple[str, ...] = ()
    input_writer_id: str = ""
    result_reader_id: str = ""
    remote_template_id: str = ""
    priority: int = 100
    notes: Tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_official(self) -> bool:
        return self.support_level == ProgramSupportLevel.OFFICIAL

    @property
    def is_maintenance_only(self) -> bool:
        return self.support_level == ProgramSupportLevel.MAINTENANCE_ONLY

    @property
    def is_interchange(self) -> bool:
        return self.support_level == ProgramSupportLevel.INTERCHANGE

    @property
    def is_not_planned(self) -> bool:
        return self.support_level == ProgramSupportLevel.NOT_PLANNED

    @property
    def all_extensions(self) -> Tuple[str, ...]:
        return tuple(dict.fromkeys((*self.input_extensions, *self.output_extensions, *self.auxiliary_extensions)))

    def has_extension(self, suffix: str) -> bool:
        normalized = normalize_extension(suffix)
        return normalized in self.all_extensions


def normalize_extension(value: str) -> str:
    text = (value or "").strip().lower()
    if not text:
        return ""
    return text if text.startswith(".") else f".{text}"


def normalize_extensions(values: Iterable[str]) -> Tuple[str, ...]:
    return tuple(dict.fromkeys(ext for ext in (normalize_extension(v) for v in values) if ext))
