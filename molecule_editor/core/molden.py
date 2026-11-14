from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from molecule_editor.core.bonds import infer_bonds
from molecule_editor.core.calculation_results import (
    BOHR_TO_ANGSTROM,
    CalculationFrequency,
    CalculationOrbital,
    CalculationResults,
    attach_results_to_frames,
)
from molecule_editor.core.document_options import DocumentLoadOptions, coerce_load_options
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.molecule_io import normalized_symbol

_SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]")
_FLOAT_RE = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[EeDd][-+]?\d+)?")


def _to_float(text: str) -> float:
    return float(str(text).replace("D", "E").replace("d", "e"))


def split_molden_sections(text: str) -> Dict[str, List[str]]:
    sections: Dict[str, List[str]] = {}
    current = "header"
    sections[current] = []
    for line in text.splitlines():
        match = _SECTION_RE.match(line)
        if match:
            current = match.group(1).strip().lower()
            sections.setdefault(current, [])
            # Keep the section declaration in case it includes unit metadata,
            # e.g. [Atoms] Angs or [Atoms] AU.
            sections[current].append(line)
            continue
        sections.setdefault(current, []).append(line)
    return sections


def _section_by_prefix(sections: Dict[str, List[str]], prefix: str) -> List[str]:
    prefix = prefix.lower()
    if prefix in sections:
        return sections[prefix]
    # Prefer bracket section names whose first token matches the requested
    # prefix.  This avoids treating [Molden Format] as [MO].
    for key, lines in sections.items():
        first = key.split()[0] if key.split() else key
        if first == prefix:
            return lines
    for key, lines in sections.items():
        if key.startswith(prefix) and key != "molden format":
            return lines
    return []


def parse_molden_atoms(sections: Dict[str, List[str]]) -> List[Atom]:
    lines = _section_by_prefix(sections, "atoms")
    if not lines:
        raise ValueError("Molden [Atoms] セクションが見つかりません。")
    unit_line = lines[0].lower() if lines else ""
    scale = BOHR_TO_ANGSTROM if ("au" in unit_line or "bohr" in unit_line) and "angs" not in unit_line else 1.0
    atoms: List[Atom] = []
    for line in lines[1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("["):
            continue
        parts = stripped.split()
        if len(parts) < 6:
            continue
        # Common Molden: label atom_index atomic_number x y z.
        # Some writers omit atom_index: label atomic_number x y z.
        try:
            if len(parts) >= 6:
                symbol = normalized_symbol(parts[0])
                atomic_number = int(float(parts[2]))
                x, y, z = _to_float(parts[-3]) * scale, _to_float(parts[-2]) * scale, _to_float(parts[-1]) * scale
                if symbol == "X" and atomic_number > 0:
                    from molecule_editor.core.molecule_io import ATOMIC_NUMBER_TO_SYMBOL

                    symbol = ATOMIC_NUMBER_TO_SYMBOL[atomic_number]
                atoms.append(Atom(symbol, x, y, z))
        except Exception:
            continue
    if not atoms:
        raise ValueError("Molden [Atoms] から原子座標を検出できませんでした。")
    return atoms


def parse_molden_orbitals(sections: Dict[str, List[str]]) -> List[CalculationOrbital]:
    lines = _section_by_prefix(sections, "mo")
    orbitals: List[CalculationOrbital] = []
    if not lines:
        return orbitals
    index = 0
    energy: Optional[float] = None
    occ: Optional[float] = None
    spin = ""
    sym = ""
    seen_header = False

    def flush() -> None:
        nonlocal index, energy, occ, spin, sym, seen_header
        if seen_header:
            index += 1
            orbitals.append(CalculationOrbital(index=index, energy_hartree=energy, occupation=occ, spin=spin, symmetry=sym))
        energy = None
        occ = None
        spin = ""
        sym = ""
        seen_header = False

    for raw in lines[1:]:
        line = raw.strip()
        if not line:
            continue
        lower = line.lower()
        if lower.startswith("sym="):
            if seen_header:
                flush()
            sym = line.split("=", 1)[1].strip()
            seen_header = True
        elif lower.startswith("ene="):
            try:
                energy = _to_float(line.split("=", 1)[1].split()[0])
            except Exception:
                energy = None
            seen_header = True
        elif lower.startswith("spin="):
            spin = line.split("=", 1)[1].strip()
            seen_header = True
        elif lower.startswith("occup="):
            try:
                occ = _to_float(line.split("=", 1)[1].split()[0])
            except Exception:
                occ = None
            seen_header = True
    flush()
    return orbitals


def parse_molden_frequencies(sections: Dict[str, List[str]], atom_count: int = 0) -> List[CalculationFrequency]:
    freq_lines = _section_by_prefix(sections, "freq")
    if not freq_lines:
        return []
    values: List[float] = []
    for line in freq_lines[1:]:
        for token in _FLOAT_RE.findall(line):
            try:
                values.append(_to_float(token))
            except Exception:
                pass
    intensities = _parse_numeric_section(sections, "int")
    raman = _parse_numeric_section(sections, "raman")
    displacements = _parse_molden_normal_modes(sections, len(values), atom_count)
    modes: List[CalculationFrequency] = []
    for i, freq in enumerate(values, start=1):
        modes.append(
            CalculationFrequency(
                index=i,
                frequency_cm1=freq,
                ir_intensity=intensities[i - 1] if i - 1 < len(intensities) else None,
                raman_activity=raman[i - 1] if i - 1 < len(raman) else None,
                displacements=tuple(displacements[i - 1]) if i - 1 < len(displacements) else (),
            )
        )
    return modes


def _parse_numeric_section(sections: Dict[str, List[str]], prefix: str) -> List[float]:
    lines = _section_by_prefix(sections, prefix)
    out: List[float] = []
    for line in lines[1:]:
        for token in _FLOAT_RE.findall(line):
            try:
                out.append(_to_float(token))
            except Exception:
                pass
    return out


def _parse_molden_normal_modes(sections: Dict[str, List[str]], mode_count: int, atom_count: int) -> List[List[Tuple[float, float, float]]]:
    lines = _section_by_prefix(sections, "fr-norm-coord")
    if not lines or mode_count <= 0 or atom_count <= 0:
        return []
    modes: List[List[Tuple[float, float, float]]] = []
    current: List[Tuple[float, float, float]] = []
    for line in lines[1:]:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith("vibration"):
            if current:
                modes.append(current)
                current = []
            continue
        parts = stripped.split()
        if len(parts) >= 3:
            try:
                current.append((_to_float(parts[0]), _to_float(parts[1]), _to_float(parts[2])))
            except Exception:
                pass
    if current:
        modes.append(current)
    return modes[:mode_count]


def read_molden(path: str, options: DocumentLoadOptions | None = None) -> Molecule:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    sections = split_molden_sections(text)
    atoms = parse_molden_atoms(sections)
    opts = coerce_load_options(options)
    mol = Molecule(name=Path(path).name, path=path, atoms=atoms, bonds=[], source_format="molden", read_only=True)
    infer_bonds(mol)
    from molecule_editor.core.bond_order_inference import apply_auto_bond_order_inference, mark_inferred_bond_connectivity

    mark_inferred_bond_connectivity(mol, source="distance")
    apply_auto_bond_order_inference(mol, mode=opts.auto_bond_order_inference)
    orbitals = parse_molden_orbitals(sections)
    frequencies = parse_molden_frequencies(sections, atom_count=len(atoms))
    results = CalculationResults(
        program="Molden",
        source_path=str(path),
        title=Path(path).name,
        structures=(mol,),
        frequencies=tuple(frequencies),
        orbitals=tuple(orbitals),
        messages=tuple(),
        raw={"sections": sorted(sections)},
    )
    return attach_results_to_frames(results)[0]


def read_molden_all(path: str, options: DocumentLoadOptions | None = None) -> List[Molecule]:
    return [read_molden(path, options)]
