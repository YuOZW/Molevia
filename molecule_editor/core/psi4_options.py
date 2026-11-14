from __future__ import annotations

"""PSI4 input option models used by the Stage 15 writer."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Psi4Options:
    method: str = "b3lyp"
    basis: str = "def2-svp"
    reference: str = "rhf"
    scf_type: str = "df"
    memory_gb: int = 8
    threads: int = 4
    solvent_method: str = ""
    solvent: str = ""
    cubeprop: bool = False
    properties: tuple[str, ...] = ("dipole",)
    extra_set_lines: tuple[str, ...] = field(default_factory=tuple)
    extra_commands: tuple[str, ...] = field(default_factory=tuple)

    def normalized_method(self) -> str:
        return (self.method or "b3lyp").strip()

    def normalized_basis(self) -> str:
        return (self.basis or "def2-svp").strip()

    def set_lines(self) -> tuple[str, ...]:
        lines = [
            f"basis {self.normalized_basis()}",
            f"reference {self.reference.strip() or 'rhf'}",
            f"scf_type {self.scf_type.strip() or 'df'}",
        ]
        if self.solvent_method and self.solvent_method.lower() not in {"none", "なし"}:
            lines.append(f"pcm true")
            if self.solvent:
                lines.append(f"pcm_scf_type total")
        lines.extend(line.strip() for line in self.extra_set_lines if line.strip())
        return tuple(lines)
