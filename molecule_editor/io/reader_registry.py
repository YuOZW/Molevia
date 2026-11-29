from __future__ import annotations

"""Lightweight structure-reader registry.

Only module paths and function names are stored here.  Importing this registry
must not import heavy parsers such as CIF, FCHK, Cube, Gaussian, LAMMPS, or
plot/VTK helpers.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence


@dataclass(frozen=True)
class ReaderSpec:
    extensions: tuple[str, ...]
    module: str
    function: str
    label: str = ""
    may_return_many: bool = True


_READER_SPECS: tuple[ReaderSpec, ...] = (
    ReaderSpec((".xyz",), "molecule_editor.core.molecule_io", "read_xyz_all", "XYZ coordinates"),
    ReaderSpec((".mol",), "molecule_editor.core.molecule_io", "read_mol", "MDL MOL", may_return_many=False),
    ReaderSpec((".sdf",), "molecule_editor.core.molecule_io", "read_sdf_all", "SDF molecules"),
    ReaderSpec((".mol2",), "molecule_editor.core.molecule_io", "read_mol2", "Tripos MOL2", may_return_many=False),
    ReaderSpec((".pdb",), "molecule_editor.core.molecule_io", "read_pdb", "PDB", may_return_many=False),
    ReaderSpec((".com", ".gjf"), "molecule_editor.core.molecule_io", "read_gaussian_input", "Gaussian input", may_return_many=False),
    ReaderSpec((".cif",), "molecule_editor.core.molecule_io", "read_cif_all", "CIF crystal"),
    ReaderSpec((".molevia-scene",), "molecule_editor.crystal.scene_storage", "read_crystal_scene", "Molevia crystal scene", may_return_many=False),
    ReaderSpec((".cube", ".cub"), "molecule_editor.core.molecule_io", "read_cube_structure", "Gaussian cube", may_return_many=False),
    ReaderSpec((".fchk", ".fch"), "molecule_editor.core.fchk", "read_fchk", "Gaussian formatted checkpoint", may_return_many=False),
    ReaderSpec((".molden", ".mold"), "molecule_editor.core.molden", "read_molden_all", "Molden"),
    ReaderSpec((".dump", ".lammpstrj"), "molecule_editor.core.lammps_dump", "read_lammps_dump_all", "LAMMPS dump"),
    ReaderSpec((".log", ".out"), "molecule_editor.core.molecule_io", "read_output_log_all", "Calculation output"),
)


def reader_specs() -> tuple[ReaderSpec, ...]:
    return _READER_SPECS


def supported_extensions() -> tuple[str, ...]:
    exts: list[str] = []
    for spec in _READER_SPECS:
        exts.extend(spec.extensions)
    return tuple(sorted(set(exts)))


def reader_spec_for_suffix(suffix: str) -> ReaderSpec | None:
    s = str(suffix or "").lower()
    for spec in _READER_SPECS:
        if s in spec.extensions:
            return spec
    return None


def reader_spec_for_path(path: str | Path) -> ReaderSpec | None:
    return reader_spec_for_suffix(Path(path).suffix)
