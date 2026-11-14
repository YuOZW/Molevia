from __future__ import annotations

"""Conservative xTB result readers for stage 16.

The reader intentionally targets common xTB text artifacts without depending on
xTB itself.  It extracts scalar energies, optimized structures from nearby XYZ
files, charges, dipoles, and a simple vibration spectrum when present.
"""

import re
from pathlib import Path
from typing import Iterable

from molecule_editor.core.calculation_results import (
    AtomicCharge,
    CalculationEnergy,
    CalculationFrequency,
    CalculationReaderDiagnostic,
    CalculationResults,
    DipoleMoment,
    attach_results_to_frames,
)
from molecule_editor.core.models import Molecule
from molecule_editor.core.molecule_io import read_xyz_all

_ENERGY_PATTERNS = [
    re.compile(r"TOTAL\s+ENERGY\s+(-?\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?)", re.IGNORECASE),
    re.compile(r"total\s+energy\s+[:=]\s*(-?\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?)", re.IGNORECASE),
    re.compile(r"\|\s*TOTAL ENERGY\s+(-?\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?)", re.IGNORECASE),
]

_XTB_TOTAL_ENERGY_MARKER = re.compile(r"\|\s*total\s+energy\s+[-+]?\d", re.IGNORECASE)
_XTB_SPACED_BANNER = re.compile(r"\bx\s*t\s*b\b", re.IGNORECASE)


def is_xtb_output(path: str | Path) -> bool:
    text = Path(path).read_text(encoding="utf-8", errors="replace")[:8192].lower()
    if "xtb" in text or "gfn2-xtb" in text or "gfn1-xtb" in text or "gfn0-xtb" in text or _XTB_SPACED_BANNER.search(text):
        return True
    # Some stripped xTB logs omit the banner but keep characteristic energy and
    # dipole lines.
    return bool(_XTB_TOTAL_ENERGY_MARKER.search(text) and "molecular dipole" in text)


def _parse_energies(lines: list[str]) -> tuple[CalculationEnergy, ...]:
    energies: list[CalculationEnergy] = []
    for line in lines:
        for pat in _ENERGY_PATTERNS:
            m = pat.search(line)
            if m:
                try:
                    energies.append(CalculationEnergy(step=len(energies) + 1, energy_hartree=float(m.group(1)), label="xTB total energy"))
                except ValueError:
                    pass
                break
    return tuple(energies)


def _parse_dipole(lines: list[str]) -> DipoleMoment | None:
    for i, line in enumerate(lines):
        low = line.lower()
        if "molecular dipole" in low or "dipole moment" in low:
            window = "\n".join(lines[i:i + 6])
            nums = [float(x) for x in re.findall(r"[-+]?\d+\.\d+(?:[Ee][+-]?\d+)?", window)]
            if len(nums) >= 3:
                return DipoleMoment(nums[-3], nums[-2], nums[-1])
    return None


def _read_charges(path: Path, structures: list[Molecule]) -> tuple[AtomicCharge, ...]:
    charges_path = path.with_name("charges")
    if not charges_path.exists():
        return ()
    values: list[float] = []
    for raw in charges_path.read_text(encoding="utf-8", errors="replace").splitlines():
        for part in raw.split():
            try:
                values.append(float(part))
            except ValueError:
                pass
    atoms = structures[-1].atoms if structures else []
    result: list[AtomicCharge] = []
    for i, value in enumerate(values[:len(atoms)]):
        result.append(AtomicCharge(i, atoms[i].symbol, value, kind="xTB charges"))
    return tuple(result)


def _read_frequencies(path: Path) -> tuple[CalculationFrequency, ...]:
    for name in ("vibspectrum", "vibspectrum.dat", "g98.out"):
        fpath = path.with_name(name)
        if not fpath.exists():
            continue
        modes: list[CalculationFrequency] = []
        for line in fpath.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) < 2:
                continue
            try:
                freq = float(parts[0])
                inten = float(parts[1])
            except ValueError:
                continue
            modes.append(CalculationFrequency(len(modes) + 1, freq, ir_intensity=inten))
        if modes:
            return tuple(modes)
    return ()


def _find_structures(path: Path) -> list[Molecule]:
    candidates = [path.with_name("xtbopt.xyz"), path.with_suffix(".xyz")]
    sibling_xyz = sorted(p for p in path.parent.glob("*.xyz") if p.is_file())
    if len(sibling_xyz) == 1 and sibling_xyz[0] not in candidates:
        candidates.append(sibling_xyz[0])
    for c in candidates:
        if c.exists():
            try:
                frames = read_xyz_all(str(c))
                for frame in frames:
                    frame.source_format = "xtb_result"
                    frame.metadata.setdefault("program", "xTB")
                    frame.metadata.setdefault("program_id", "xtb")
                return frames
            except Exception:
                continue
    return []


def read_xtb_results(path: str | Path) -> CalculationResults:
    path = Path(path)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    structures = _find_structures(path)
    diagnostics: list[CalculationReaderDiagnostic] = []
    if not structures:
        # A text-only output is still useful as a result summary.
        structures = [Molecule(path.name, str(path), atoms=[], source_format="xtb_result", read_only=True, metadata={"program": "xTB", "program_id": "xtb"})]
        diagnostics.append(CalculationReaderDiagnostic("warning", "xtb.structure.missing", "No optimized xTB structure file was found next to the output.", section="Geometry"))
    return CalculationResults(
        program="xTB",
        source_path=str(path),
        title=path.name,
        method="xTB",
        structures=tuple(structures),
        energies=_parse_energies(lines),
        frequencies=_read_frequencies(path),
        charges=_read_charges(path, structures),
        dipole=_parse_dipole(lines),
        messages=("xTB result reader uses conservative text parsing; verify production runs against original logs.",),
        diagnostics=tuple(diagnostics),
        raw={"reader": "xtb_results"},
    )


def read_xtb_results_all(path: str | Path) -> list[Molecule]:
    return attach_results_to_frames(read_xtb_results(path))
