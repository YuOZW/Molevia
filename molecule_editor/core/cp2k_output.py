from __future__ import annotations

"""Conservative CP2K output reader foundation for Molevia 1.1.87."""

import re
from pathlib import Path

from molecule_editor.core.bonds import infer_bonds
from molecule_editor.core.calculation_results import (
    AtomicCharge,
    CalculationEnergy,
    CalculationReaderDiagnostic,
    CalculationResults,
    DipoleMoment,
    attach_results_to_frames,
)
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.molecule_io import normalized_symbol

_FLOAT = r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[EeDd][-+]?\d+)?"
_ENERGY_RE = re.compile(r"ENERGY\|.*?energy\s*\(a\.u\.\)\s*:\s*(%s)" % _FLOAT, re.IGNORECASE)


def _to_float(text: str) -> float:
    return float(str(text).replace("D", "E").replace("d", "e"))


def is_cp2k_output(path: str | Path) -> bool:
    text = Path(path).read_text(encoding="utf-8", errors="replace")[:65536].lower()
    return "cp2k|" in text or "cp2k version" in text or "quickstep" in text and "force_eval" in text


def _parse_coord_block(lines: list[str]) -> Molecule | None:
    atoms: list[Atom] = []
    in_block = False
    for line in lines:
        stripped = line.strip()
        upper = stripped.upper()
        if upper == "&COORD" or upper.startswith("&COORD "):
            in_block = True
            atoms = []
            continue
        if in_block and (upper.startswith("&END") or upper.startswith("END")):
            break
        if not in_block or not stripped:
            continue
        parts = stripped.replace(",", " ").split()
        if len(parts) >= 4:
            try:
                atoms.append(Atom(normalized_symbol(parts[0]), _to_float(parts[1]), _to_float(parts[2]), _to_float(parts[3])))
            except Exception:
                pass
    if not atoms:
        # CP2K output often echoes a compact ATOMIC COORDINATES table instead of
        # an input &COORD block.  Parse only straightforward rows here.
        capture = False
        for line in lines:
            low = line.lower()
            if "atomic coordinates" in low and "angstrom" in low:
                capture = True
                atoms = []
                continue
            if capture:
                parts = line.split()
                if len(parts) >= 5:
                    try:
                        offset = 1 if parts[0].isdigit() else 0
                        sym = normalized_symbol(parts[offset])
                        atoms.append(Atom(sym, _to_float(parts[-3]), _to_float(parts[-2]), _to_float(parts[-1])))
                        continue
                    except Exception:
                        pass
                if atoms and not line.strip():
                    break
    if not atoms:
        return None
    mol = Molecule("CP2K structure", "", atoms=atoms, source_format="cp2k_output", read_only=True, metadata={"program": "CP2K", "program_id": "cp2k"})
    infer_bonds(mol)
    from molecule_editor.core.bond_order_inference import mark_inferred_bond_connectivity

    mark_inferred_bond_connectivity(mol, source="distance")
    return mol


def _parse_energies(lines: list[str]) -> tuple[CalculationEnergy, ...]:
    energies: list[CalculationEnergy] = []
    for line in lines:
        m = _ENERGY_RE.search(line)
        if not m:
            m = re.search(r"Total\s+energy\s*[:=]\s*(%s)" % _FLOAT, line, re.IGNORECASE)
        if m:
            try:
                energies.append(CalculationEnergy(len(energies) + 1, _to_float(m.group(1)), "CP2K energy"))
            except Exception:
                pass
    return tuple(energies)


def _parse_charges(lines: list[str], atoms: list[Atom]) -> tuple[AtomicCharge, ...]:
    charges: list[AtomicCharge] = []
    in_block = False
    for line in lines:
        low = line.lower()
        if "mulliken" in low and ("population" in low or "charge" in low):
            in_block = True
            charges = []
            continue
        if in_block:
            parts = line.split()
            if len(parts) >= 4:
                try:
                    idx = int(parts[0]) - 1
                    symbol = normalized_symbol(parts[-2])
                    value = _to_float(parts[-1])
                except Exception:
                    if charges and not line.strip():
                        break
                    continue
                if idx >= 0:
                    if idx < len(atoms):
                        symbol = atoms[idx].symbol
                    charges.append(AtomicCharge(idx, symbol, value, kind="CP2K Mulliken"))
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


def read_cp2k_output(path: str | Path) -> CalculationResults:
    path = Path(path)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    mol = _parse_coord_block(lines)
    diagnostics: list[CalculationReaderDiagnostic] = []
    if mol is None:
        mol = Molecule(path.name, str(path), atoms=[], source_format="cp2k_output", read_only=True, metadata={"program": "CP2K", "program_id": "cp2k"})
        diagnostics.append(CalculationReaderDiagnostic("warning", "cp2k.structure.missing", "No CP2K coordinate block was parsed.", section="Geometry"))
    mol.name = path.name
    mol.path = str(path)
    return CalculationResults(
        program="CP2K",
        source_path=str(path),
        title=path.name,
        method="CP2K/Quickstep" if any("quickstep" in line.lower() for line in lines) else "CP2K",
        structures=(mol,),
        energies=_parse_energies(lines),
        charges=_parse_charges(lines, mol.atoms),
        dipole=_parse_dipole(lines),
        messages=("CP2K reader foundation parses common coordinate, energy, charge, and dipole sections conservatively.",),
        diagnostics=tuple(diagnostics),
        raw={"reader": "cp2k_output"},
    )


def read_cp2k_output_all(path: str | Path) -> list[Molecule]:
    return attach_results_to_frames(read_cp2k_output(path))
