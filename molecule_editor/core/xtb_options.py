from __future__ import annotations

"""Structured xTB option helpers for input generation.

This module complements :mod:`xtb_input_writer` with small validation and
normalization helpers.  It stays GUI-free so the same objects can be reused by
remote-job packaging, calculation setup tabs, and future result readers.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Iterable


class XtbRunType(str, Enum):
    SINGLE_POINT = "single_point"
    OPTIMIZE = "optimize"
    FREQUENCY = "frequency"
    OPT_FREQ = "optimize_frequency"
    MD = "md"


@dataclass(frozen=True)
class XtbConstraint:
    kind: str
    atom_indices: tuple[int, ...]
    value: float | None = None
    force_constant: float | None = None

    def to_input_line(self) -> str:
        indices = ",".join(str(i + 1) for i in self.atom_indices)
        parts = [self.kind.lower(), indices]
        if self.value is not None:
            parts.append(f"{self.value:g}")
        if self.force_constant is not None:
            parts.append(f"{self.force_constant:g}")
        return ": ".join([parts[0], ", ".join(parts[1:])])


@dataclass(frozen=True)
class XtbMdOptions:
    enabled: bool = False
    temperature: float = 300.0
    time_ps: float = 5.0
    timestep_fs: float = 1.0
    dump_fs: float = 50.0

    def command_args(self) -> list[str]:
        if not self.enabled:
            return []
        return [
            "--md",
            "--temp",
            f"{self.temperature:g}",
            "--time",
            f"{self.time_ps:g}",
            "--step",
            f"{self.timestep_fs:g}",
            "--dump",
            f"{self.dump_fs:g}",
        ]


def normalize_xtb_method(method: str) -> str:
    text = (method or "").strip().upper().replace(" ", "")
    mapping = {
        "GFN2-XTB": "GFN2-xTB",
        "GFN1-XTB": "GFN1-xTB",
        "GFN0-XTB": "GFN0-xTB",
        "GFN-FF": "GFN-FF",
        "GFNFF": "GFN-FF",
    }
    return mapping.get(text, method.strip() or "GFN2-xTB")


def xtb_constraint_block(constraints: Iterable[XtbConstraint]) -> str:
    lines = [constraint.to_input_line() for constraint in constraints]
    if not lines:
        return ""
    return "$constrain\n" + "\n".join(lines) + "\n$end\n"
