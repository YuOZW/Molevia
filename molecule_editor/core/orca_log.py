from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from molecule_editor.core.bonds import infer_bonds
from molecule_editor.core.calculation_results import (
    AtomicCharge,
    CalculationEnergy,
    CalculationFrequency,
    CalculationOrbital,
    CalculationReaderDiagnostic,
    CalculationResults,
    DipoleMoment,
    attach_results_to_frames,
)
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.molecule_io import normalized_symbol

_FLOAT = r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[EeDd][-+]?\d+)?"


def _to_float(text: str) -> float:
    return float(str(text).replace("D", "E").replace("d", "e"))


def is_orca_output(path_or_text: str) -> bool:
    """Return True when the given text or file path looks like ORCA output."""

    text = path_or_text
    # Treat strings containing newlines as content.  Only short, path-like
    # strings are probed on disk so arbitrary output text never becomes an
    # invalid gigantic file name.
    if "\n" not in path_or_text and len(path_or_text) < 4096:
        try:
            p = Path(path_or_text)
            if p.exists():
                text = p.read_text(encoding="utf-8", errors="replace")[:200000]
        except OSError:
            text = path_or_text
    upper = text.upper()
    return "O   R   C   A" in upper or "ORCA TERMINATED" in upper or ("PROGRAM VERSION" in upper and "ORCA" in upper)


def _parse_charge_multiplicity(text: str) -> Tuple[Optional[int], Optional[int]]:
    charge: Optional[int] = None
    multiplicity: Optional[int] = None
    m = re.search(r"Total\s+Charge\s+Charge\s+([-+]?\d+)", text, re.IGNORECASE)
    if not m:
        m = re.search(r"\bCharge\s*\.\.\.\s*([-+]?\d+)", text, re.IGNORECASE)
    if m:
        try:
            charge = int(m.group(1))
        except Exception:
            pass
    m = re.search(r"Multiplicity\s+Mult\s+(\d+)", text, re.IGNORECASE)
    if not m:
        m = re.search(r"\bMultiplicity\s*\.\.\.\s*(\d+)", text, re.IGNORECASE)
    if m:
        try:
            multiplicity = int(m.group(1))
        except Exception:
            pass
    return charge, multiplicity


def _parse_method_basis(text: str) -> Tuple[str, str]:
    method = ""
    basis = ""
    m = re.search(r"(?:Hamiltonian|Method)\s*[:=]\s*([^\n]+)", text, re.IGNORECASE)
    if m:
        method = m.group(1).strip()
    m = re.search(r"(?:Basis\s+set|Your\s+calculation\s+utilizes\s+the\s+basis)\s*[:=]?\s*([^\n]+)", text, re.IGNORECASE)
    if m:
        basis = m.group(1).strip()
    return method[:120], basis[:120]


def _parse_cartesian_blocks(text: str) -> List[List[Atom]]:
    lines = text.splitlines()
    blocks: List[List[Atom]] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        upper = line.upper()
        if "CARTESIAN COORDINATES" in upper and "ANGSTROEM" in upper:
            i += 1
            # Skip separator/header lines.
            while i < len(lines) and (not lines[i].strip() or set(lines[i].strip()) <= {"-"} or "NO" in lines[i].upper() and "ATOM" in lines[i].upper()):
                i += 1
            atoms: List[Atom] = []
            while i < len(lines):
                stripped = lines[i].strip()
                if not stripped or set(stripped) <= {"-"}:
                    break
                parts = stripped.split()
                # ORCA coordinate lines are usually: C 0.0 0.0 0.0
                if len(parts) >= 4:
                    try:
                        sym = normalized_symbol(parts[0])
                        x, y, z = _to_float(parts[-3]), _to_float(parts[-2]), _to_float(parts[-1])
                        atoms.append(Atom(sym, x, y, z))
                    except Exception:
                        pass
                i += 1
            if atoms:
                blocks.append(atoms)
        i += 1
    return blocks


def _parse_energies(text: str) -> List[CalculationEnergy]:
    out: List[CalculationEnergy] = []
    for m in re.finditer(r"FINAL SINGLE POINT ENERGY\s+(%s)" % _FLOAT, text, re.IGNORECASE):
        try:
            out.append(CalculationEnergy(step=len(out) + 1, energy_hartree=_to_float(m.group(1)), label="FINAL SINGLE POINT ENERGY"))
        except Exception:
            pass
    if not out:
        for m in re.finditer(r"Total Energy\s*:\s*(%s)" % _FLOAT, text, re.IGNORECASE):
            try:
                out.append(CalculationEnergy(step=len(out) + 1, energy_hartree=_to_float(m.group(1)), label="Total Energy"))
            except Exception:
                pass
    return out


def _parse_frequencies(text: str) -> List[CalculationFrequency]:
    lines = text.splitlines()
    modes: List[CalculationFrequency] = []
    in_freq = False
    for line in lines:
        upper = line.upper()
        if "VIBRATIONAL FREQUENCIES" in upper:
            in_freq = True
            continue
        if in_freq and ("NORMAL MODES" in upper or "IR SPECTRUM" in upper or "THERMOCHEMISTRY" in upper):
            break
        if in_freq:
            m = re.match(r"\s*(\d+)\s*:\s*(%s)\s*cm" % _FLOAT, line, re.IGNORECASE)
            if m:
                try:
                    modes.append(CalculationFrequency(index=int(m.group(1)), frequency_cm1=_to_float(m.group(2))))
                except Exception:
                    pass
    intensities = _parse_ir_intensities(text)
    if intensities and modes:
        by_index = {idx: inten for idx, inten in intensities}
        modes = [
            CalculationFrequency(
                index=m.index,
                frequency_cm1=m.frequency_cm1,
                ir_intensity=by_index.get(m.index),
                raman_activity=m.raman_activity,
                reduced_mass=m.reduced_mass,
                force_constant=m.force_constant,
                displacements=m.displacements,
            )
            for m in modes
        ]
    return modes


def _parse_ir_intensities(text: str) -> List[Tuple[int, float]]:
    lines = text.splitlines()
    out: List[Tuple[int, float]] = []
    in_ir = False
    for line in lines:
        upper = line.upper()
        if "IR SPECTRUM" in upper:
            in_ir = True
            continue
        if in_ir and ("RAMAN" in upper or "THERMOCHEMISTRY" in upper or "MULLIKEN" in upper or "DIPOLE" in upper or ("VIBRATIONAL" in upper and "IR SPECTRUM" not in upper)):
            if out:
                break
        if in_ir:
            parts = line.split()
            if len(parts) >= 3:
                try:
                    idx = int(parts[0].rstrip(":"))
                    nums = [_to_float(p) for p in parts[1:] if re.fullmatch(_FLOAT, p.replace("D", "E").replace("d", "e"))]
                    if nums:
                        out.append((idx, nums[-1]))
                except Exception:
                    pass
    return out



def _parse_orbitals(text: str) -> List[CalculationOrbital]:
    lines = text.splitlines()
    orbitals: List[CalculationOrbital] = []
    in_block = False
    for line in lines:
        upper = line.upper()
        if "ORBITAL ENERGIES" in upper:
            in_block = True
            orbitals = []
            continue
        if in_block and ("MOLECULAR ORBITALS" in upper or "MULLIKEN" in upper or "LOEWDIN" in upper or "DIPOLE" in upper or "CARTESIAN" in upper):
            if orbitals:
                break
        if not in_block:
            continue
        stripped = line.strip()
        if not stripped or set(stripped) <= {"-"} or stripped.upper().startswith("NO"):
            continue
        parts = stripped.split()
        if len(parts) >= 4:
            try:
                idx = int(parts[0]) + 1
                occ = _to_float(parts[1])
                eh = _to_float(parts[2])
            except Exception:
                continue
            orbitals.append(CalculationOrbital(index=idx, energy_hartree=eh, occupation=occ))
    return orbitals

def _parse_mulliken_charges(text: str, atoms: Sequence[Atom]) -> List[AtomicCharge]:
    lines = text.splitlines()
    out: List[AtomicCharge] = []
    in_block = False
    for line in lines:
        upper = line.upper()
        if "MULLIKEN ATOMIC CHARGES" in upper and "SPIN" not in upper:
            in_block = True
            out = []
            continue
        if in_block:
            stripped = line.strip()
            if not stripped or set(stripped) <= {"-"}:
                if out:
                    break
                continue
            # Common ORCA: 0 C : -0.123456
            m = re.match(r"\s*(\d+)\s+([A-Za-z]{1,2})\s*:?\s*(%s)" % _FLOAT, line)
            if m:
                try:
                    idx = int(m.group(1))
                    out.append(AtomicCharge(atom_index=idx, symbol=normalized_symbol(m.group(2)), charge=_to_float(m.group(3)), kind="Mulliken"))
                except Exception:
                    pass
    if out:
        return out
    # Fallback: parse any compact charge lines after the header.
    return []


def _parse_dipole(text: str) -> Optional[DipoleMoment]:
    # Prefer total dipole components in Debye when present.
    patterns = [
        r"Total Dipole Moment\s*:?\s*(%s)\s+(%s)\s+(%s)" % (_FLOAT, _FLOAT, _FLOAT),
        r"Total Dipole Moment\s*\(Debye\)\s*:?\s*(%s)\s+(%s)\s+(%s)" % (_FLOAT, _FLOAT, _FLOAT),
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            try:
                return DipoleMoment(_to_float(m.group(1)), _to_float(m.group(2)), _to_float(m.group(3)))
            except Exception:
                pass
    # ORCA dipole section often has X/Y/Z lines followed by magnitude.
    m = re.search(r"Dipole Moment.*?X\s+(%s).*?Y\s+(%s).*?Z\s+(%s)" % (_FLOAT, _FLOAT, _FLOAT), text, re.IGNORECASE | re.DOTALL)
    if m:
        try:
            return DipoleMoment(_to_float(m.group(1)), _to_float(m.group(2)), _to_float(m.group(3)))
        except Exception:
            pass
    return None


def read_orca_results(path: str | Path) -> CalculationResults:
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    if not is_orca_output(text):
        raise ValueError("ORCA output として認識できませんでした。")
    blocks = _parse_cartesian_blocks(text)
    diagnostics: List[CalculationReaderDiagnostic] = []
    frames: List[Molecule] = []
    if not blocks:
        frames.append(Molecule(path.name, str(path), atoms=[], source_format="orca_output", read_only=True, metadata={"program": "ORCA", "program_id": "orca"}))
        diagnostics.append(CalculationReaderDiagnostic("warning", "orca.structure.missing", "No ORCA Cartesian coordinate block was parsed.", section="Geometry"))
    else:
        for i, atoms in enumerate(blocks, start=1):
            name = path.name if len(blocks) == 1 else f"{path.name} frame {i}"
            mol = Molecule(name=name, path=str(path), atoms=[Atom(a.symbol, a.x, a.y, a.z, a.charge) for a in atoms], bonds=[], source_format="orca_output", read_only=True, metadata={"program": "ORCA", "program_id": "orca"})
            infer_bonds(mol)
            from molecule_editor.core.bond_order_inference import mark_inferred_bond_connectivity

            mark_inferred_bond_connectivity(mol, source="distance")
            frames.append(mol)
    final_atoms = frames[-1].atoms if frames else []
    messages: List[str] = []
    if "ORCA TERMINATED NORMALLY" not in text.upper():
        messages.append("ORCA normal termination marker was not found.")
        diagnostics.append(CalculationReaderDiagnostic("warning", "orca.termination.missing", "ORCA normal termination marker was not found.", section="Termination"))
    charge, multiplicity = _parse_charge_multiplicity(text)
    method, basis = _parse_method_basis(text)
    return CalculationResults(
        program="ORCA",
        source_path=str(path),
        title=path.name,
        method=method,
        basis=basis,
        charge=charge,
        multiplicity=multiplicity,
        structures=tuple(frames),
        energies=tuple(_parse_energies(text)),
        frequencies=tuple(_parse_frequencies(text)),
        orbitals=tuple(_parse_orbitals(text)),
        charges=tuple(_parse_mulliken_charges(text, final_atoms)),
        dipole=_parse_dipole(text),
        messages=tuple(messages),
        diagnostics=tuple(diagnostics),
        raw={"reader": "orca_log"},
    )


def read_orca_output_all(path: str | Path) -> List[Molecule]:
    return attach_results_to_frames(read_orca_results(path))


def read_orca_output(path: str | Path) -> Molecule:
    return read_orca_output_all(path)[-1]
