from __future__ import annotations

from pathlib import Path
import shutil


def default_gaussian_executable() -> str:
    for name in ("g16", "g09", "gaussian", "g16.exe", "g09.exe"):
        found = shutil.which(name)
        if found:
            return found
    return ""


def default_xtb_executable(root: str | Path | None = None) -> str:
    for name in ("xtb", "xtb.exe"):
        found = shutil.which(name)
        if found:
            return found
    if root is not None:
        root = Path(root)
        for candidate in (root / "vendor" / "xtb" / "bin" / "xtb.exe", root / "vendor" / "xtb" / "bin" / "xtb"):
            if candidate.exists():
                return str(candidate)
    return ""

def default_psi4_executable() -> str:
    for name in ("psi4", "psi4.exe"):
        found = shutil.which(name)
        if found:
            return found
    return ""


def default_lammps_executable() -> str:
    for name in ("lmp", "lmp_mpi", "lammps", "lmp.exe", "lmp_mpi.exe", "lammps.exe"):
        found = shutil.which(name)
        if found:
            return found
    return ""

