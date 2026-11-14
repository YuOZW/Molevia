from __future__ import annotations

"""Stage 15 LAMMPS tab defaults."""

from dataclasses import dataclass


@dataclass(frozen=True)
class LammpsTabDefaults:
    units: tuple[str, ...] = ("real", "metal", "lj")
    atom_styles: tuple[str, ...] = ("full", "molecular", "atomic", "charge")
    pair_styles: tuple[str, ...] = ("lj/cut/coul/long 10.0", "lj/cut 10.0", "buck/coul/long 10.0")
