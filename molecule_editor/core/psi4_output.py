from __future__ import annotations

"""Minimal PSI4 output reader for common energy/opt/frequency workflows."""

import re
from pathlib import Path

from molecule_editor.core.calculation_results import (
    AtomicCharge,
    CalculationEnergy,
    CalculationFrequency,
    CalculationReaderDiagnostic,
    CalculationResults,
    DipoleMoment,
    attach_results_to_frames,
)
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.molecule_io import normalized_symbol

_ENERGY_RE = re.compile(r"(?:Total\s+Energy|Final\s+Energy|@\w+\s+Final\s+Energy)\s*[:=]?\s*(-?\d+\.\d+(?:[Ee][+-]?\d+)?)", re.IGNORECASE)
_FREQ_RE = re.compile(r"Freq(?:uency|uencies)?\s*[:=]?\s+(.+)", re.IGNORECASE)


def is_psi4_output(path: str | Path) -> bool:
    text = Path(path).read_text(encoding="utf-8", errors="replace")[:8192].lower()
    return "psi4" in text or "psi 4" in text or "psi4:" in text


def _parse_energies(lines: list[str]) -> tuple[CalculationEnergy, ...]:
    energies: list[CalculationEnergy] = []
    for line in lines:
        m = _ENERGY_RE.search(line)
        if m:
            try:
                energies.append(CalculationEnergy(len(energies) + 1, float(m.group(1)), "PSI4 energy"))
            except ValueError:
                pass
    return tuple(energies)


def _parse_last_geometry(lines: list[str]) -> Molecule | None:
    blocks: list[list[Atom]] = []
    i = 0
    while i < len(lines):
        low = lines[i].lower()
        if "geometry" in low and ("angstrom" in low or "cartesian" in low):
            atoms: list[Atom] = []
            j = i + 1
            while j < len(lines):
                parts = lines[j].replace(",", " ").split()
                if len(parts) >= 4:
                    # tolerate optional index column before element symbol
                    offset = 1 if re.fullmatch(r"\d+", parts[0]) else 0
                    if len(parts) >= offset + 4:
                        sym = normalized_symbol(parts[offset])
                        try:
                            atoms.append(Atom(sym, float(parts[offset + 1]), float(parts[offset + 2]), float(parts[offset + 3])))
                            j += 1
                            continue
                        except ValueError:
                            pass
                if atoms and not lines[j].strip():
                    break
                if atoms and ("--" in lines[j] or "==>" in lines[j]):
                    break
                if not atoms and j > i + 12:
                    break
                if atoms and j > i + 200:
                    break
                j += 1
            if atoms:
                blocks.append(atoms)
                i = j
        i += 1
    if not blocks:
        return None
    mol = Molecule("PSI4 structure", "", atoms=blocks[-1], source_format="psi4_output", read_only=True, metadata={"program": "PSI4", "program_id": "psi4"})
    return mol


def _parse_frequencies(lines: list[str]) -> tuple[CalculationFrequency, ...]:
    modes: list[CalculationFrequency] = []
    for line in lines:
        m = _FREQ_RE.search(line)
        if not m:
            continue
        nums = []
        for token in m.group(1).split():
            try:
                nums.append(float(token))
            except ValueError:
                pass
        for value in nums:
            modes.append(CalculationFrequency(len(modes) + 1, value))
    return tuple(modes)


def _parse_charges(lines: list[str], mol: Molecule | None) -> tuple[AtomicCharge, ...]:
    charges: list[AtomicCharge] = []
    in_block = False
    atoms = mol.atoms if mol is not None else []
    for line in lines:
        low = line.lower()
        if "mulliken" in low and "charge" in low:
            in_block = True
            continue
        if in_block:
            parts = line.split()
            if len(parts) >= 2:
                try:
                    idx = int(parts[0]) - 1
                    value = float(parts[-1])
                except ValueError:
                    if charges and not line.strip():
                        break
                    continue
                if idx >= 0:
                    symbol = atoms[idx].symbol if idx < len(atoms) else (parts[1] if len(parts) > 2 else "X")
                    charges.append(AtomicCharge(idx, symbol, value, kind="PSI4 Mulliken"))
            elif charges and not line.strip():
                break
    return tuple(charges)


def _parse_dipole(lines: list[str]) -> DipoleMoment | None:
    for i, line in enumerate(lines):
        if "dipole moment" in line.lower():
            window = "\n".join(lines[i:i + 8])
            nums = [float(x) for x in re.findall(r"[-+]?\d+\.\d+(?:[Ee][+-]?\d+)?", window)]
            if len(nums) >= 3:
                return DipoleMoment(nums[-3], nums[-2], nums[-1])
    return None


def read_psi4_output(path: str | Path) -> CalculationResults:
    path = Path(path)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    mol = _parse_last_geometry(lines)
    diagnostics: list[CalculationReaderDiagnostic] = []
    if mol is None:
        mol = Molecule(path.name, str(path), atoms=[], source_format="psi4_output", read_only=True, metadata={"program": "PSI4", "program_id": "psi4"})
        diagnostics.append(CalculationReaderDiagnostic("warning", "psi4.structure.missing", "No PSI4 geometry block was parsed.", section="Geometry"))
    mol.name = path.name
    mol.path = str(path)
    return CalculationResults(
        program="PSI4",
        source_path=str(path),
        title=path.name,
        method="PSI4",
        structures=(mol,),
        energies=_parse_energies(lines),
        frequencies=_parse_frequencies(lines),
        charges=_parse_charges(lines, mol),
        dipole=_parse_dipole(lines),
        messages=("PSI4 reader covers common energy/geometry/frequency/charge text sections.",),
        diagnostics=tuple(diagnostics),
        raw={"reader": "psi4_output"},
    )


def read_psi4_output_all(path: str | Path) -> list[Molecule]:
    return attach_results_to_frames(read_psi4_output(path))
