from __future__ import annotations

"""LAMMPS input option models.

Stage 15 deliberately avoids automatic force-field assignment.  The writer can
emit a valid skeleton data/input pair from Molevia connectivity, but users are
expected to review or replace force-field coefficients before production runs.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LammpsOptions:
    units: str = "real"
    atom_style: str = "full"
    boundary: str = "p p p"
    pair_style: str = "lj/cut/coul/long 10.0"
    bond_style: str = "harmonic"
    angle_style: str = "harmonic"
    dihedral_style: str = "opls"
    kspace_style: str = "pppm 1.0e-4"
    timestep: float = 1.0
    thermo: int = 100
    run_steps: int = 1000
    minimize: bool = False
    dump_interval: int = 100
    data_filename: str = "molecule.data"
    dump_filename: str = "traj.lammpstrj"
    pair_coeff_lines: tuple[str, ...] = field(default_factory=tuple)
    bond_coeff_lines: tuple[str, ...] = field(default_factory=tuple)
    angle_coeff_lines: tuple[str, ...] = field(default_factory=tuple)
    dihedral_coeff_lines: tuple[str, ...] = field(default_factory=tuple)
    extra_input_lines: tuple[str, ...] = field(default_factory=tuple)

    @property
    def requires_coeff_review(self) -> bool:
        return not bool(self.pair_coeff_lines)
