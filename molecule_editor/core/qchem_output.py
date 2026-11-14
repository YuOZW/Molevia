from __future__ import annotations

"""Conservative Q-Chem output reader foundation for Molevia 1.1.87.

The parser intentionally extracts only stable, common text sections and records
reader diagnostics instead of failing when optional sections are absent.  It is a
foundation reader for result-dashboard integration, not a complete Q-Chem clone.
"""

import re
from pathlib import Path

from molecule_editor.core.bonds import infer_bonds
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

_FLOAT = r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[EeDd][-+]?\d+)?"
_ENERGY_PATTERNS = (
    re.compile(r"(?:SCF\s+energy|Total\s+energy)\s+in\s+the\s+final\s+basis\s+set\s*=\s*(%s)" % _FLOAT, re.IGNORECASE),
    re.compile(r"Total\s+energy\s*=\s*(%s)" % _FLOAT, re.IGNORECASE),
    re.compile(r"Final\s+energy\s+is\s+(%s)" % _FLOAT, re.IGNORECASE),
)


def _to_float(text: str) -> float:
    return float(str(text).replace("D", "E").replace("d", "e"))


def is_qchem_output(path: str | Path) -> bool:
    text = Path(path).read_text(encoding="utf-8", errors="replace")[:65536].lower()
    return bool(re.search(r"(?m)^\s*(?:q-chem(?:\s|$)|thank you very much for using q-chem\b)", text))


def _parse_charge_multiplicity(lines: list[str]) -> tuple[int | None, int | None]:
    for i, line in enumerate(lines):
        if line.strip().lower() == "$molecule" and i + 1 < len(lines):
            for candidate in lines[i + 1:i + 5]:
                parts = candidate.split()
                if len(parts) >= 2:
                    try:
                        return int(parts[0]), int(parts[1])
                    except ValueError:
                        continue
    m = re.search(r"Charge\s*=\s*([-+]?\d+).*?Multiplicity\s*=\s*(\d+)", "\n".join(lines), re.IGNORECASE | re.DOTALL)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None, None


def _parse_molecule_block(lines: list[str]) -> Molecule | None:
    atoms: list[Atom] = []
    in_block = False
    seen_charge_line = False
    for line in lines:
        stripped = line.strip()
        low = stripped.lower()
        if low == "$molecule":
            in_block = True
            seen_charge_line = False
            atoms = []
            continue
        if in_block and low == "$end":
            break
        if not in_block or not stripped:
            continue
        parts = stripped.replace(",", " ").split()
        if not seen_charge_line and len(parts) >= 2:
            try:
                int(parts[0]); int(parts[1])
                seen_charge_line = True
                continue
            except ValueError:
                seen_charge_line = True
        if len(parts) >= 4:
            try:
                atoms.append(Atom(normalized_symbol(parts[0]), _to_float(parts[1]), _to_float(parts[2]), _to_float(parts[3])))
            except Exception:
                continue
    if not atoms:
        return None
    mol = Molecule("Q-Chem structure", "", atoms=atoms, source_format="qchem_output", read_only=True, metadata={"program": "Q-Chem", "program_id": "qchem"})
    infer_bonds(mol)
    from molecule_editor.core.bond_order_inference import mark_inferred_bond_connectivity

    mark_inferred_bond_connectivity(mol, source="distance")
    return mol


def _parse_energies(text: str) -> tuple[CalculationEnergy, ...]:
    energies: list[CalculationEnergy] = []
    for line in text.splitlines():
        for pat in _ENERGY_PATTERNS:
            m = pat.search(line)
            if m:
                try:
                    energies.append(CalculationEnergy(len(energies) + 1, _to_float(m.group(1)), "Q-Chem energy"))
                except Exception:
                    pass
                break
    return tuple(energies)


def _parse_frequencies(lines: list[str]) -> tuple[CalculationFrequency, ...]:
    modes: list[CalculationFrequency] = []
    for line in lines:
        if "frequency" not in line.lower():
            continue
        nums = []
        for token in re.findall(_FLOAT, line):
            try:
                nums.append(_to_float(token))
            except Exception:
                pass
        # Avoid treating a line number or header number as a mode when the line
        # has no actual vibrational values.
        if nums:
            for value in nums:
                modes.append(CalculationFrequency(len(modes) + 1, value))
    return tuple(modes)


def _parse_charges(lines: list[str], atoms: list[Atom]) -> tuple[AtomicCharge, ...]:
    charges: list[AtomicCharge] = []
    in_block = False
    for line in lines:
        low = line.lower()
        if "mulliken" in low and "charge" in low:
            in_block = True
            charges = []
            continue
        if in_block:
            parts = line.split()
            if len(parts) >= 3:
                try:
                    idx = int(parts[0]) - 1
                    value = _to_float(parts[-1])
                except Exception:
                    if charges and not line.strip():
                        break
                    continue
                if idx >= 0:
                    symbol = atoms[idx].symbol if idx < len(atoms) else normalized_symbol(parts[1])
                    charges.append(AtomicCharge(idx, symbol, value, kind="Q-Chem Mulliken"))
            elif charges and not line.strip():
                break
    return tuple(charges)


def _parse_dipole(lines: list[str]) -> DipoleMoment | None:
    for i, line in enumerate(lines):
        if "dipole" not in line.lower():
            continue
        window = "\n".join(lines[i:i + 8])
        nums = [_to_float(x) for x in re.findall(_FLOAT, window)]
        if len(nums) >= 3:
            return DipoleMoment(nums[-3], nums[-2], nums[-1])
    return None


def read_qchem_output(path: str | Path) -> CalculationResults:
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    mol = _parse_molecule_block(lines)
    diagnostics: list[CalculationReaderDiagnostic] = []
    if mol is None:
        mol = Molecule(path.name, str(path), atoms=[], source_format="qchem_output", read_only=True, metadata={"program": "Q-Chem", "program_id": "qchem"})
        diagnostics.append(CalculationReaderDiagnostic("warning", "qchem.structure.missing", "No Q-Chem molecular coordinate block was parsed.", section="Geometry"))
    mol.name = path.name
    mol.path = str(path)
    charge, multiplicity = _parse_charge_multiplicity(lines)
    return CalculationResults(
        program="Q-Chem",
        source_path=str(path),
        title=path.name,
        method="Q-Chem",
        charge=charge,
        multiplicity=multiplicity,
        structures=(mol,),
        energies=_parse_energies(text),
        frequencies=_parse_frequencies(lines),
        charges=_parse_charges(lines, mol.atoms),
        dipole=_parse_dipole(lines),
        messages=("Q-Chem reader foundation parses common geometry, energy, frequency, charge, and dipole sections conservatively.",),
        diagnostics=tuple(diagnostics),
        raw={"reader": "qchem_output"},
    )


def read_qchem_output_all(path: str | Path) -> list[Molecule]:
    return attach_results_to_frames(read_qchem_output(path))
