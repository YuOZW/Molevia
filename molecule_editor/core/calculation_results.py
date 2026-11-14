from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Molecule
from molecule_editor.core.program_registry import normalize_program_id, get_program

HARTREE_TO_EV = 27.211386245988
BOHR_TO_ANGSTROM = 0.529177210903


@dataclass(frozen=True)
class CalculationEnergy:
    step: int
    energy_hartree: float
    label: str = ""


@dataclass(frozen=True)
class CalculationFrequency:
    index: int
    frequency_cm1: float
    ir_intensity: Optional[float] = None
    raman_activity: Optional[float] = None
    reduced_mass: Optional[float] = None
    force_constant: Optional[float] = None
    displacements: Tuple[Tuple[float, float, float], ...] = ()


@dataclass(frozen=True)
class CalculationOrbital:
    index: int
    energy_hartree: Optional[float] = None
    occupation: Optional[float] = None
    spin: str = ""
    symmetry: str = ""

    @property
    def energy_ev(self) -> Optional[float]:
        if self.energy_hartree is None:
            return None
        return float(self.energy_hartree) * HARTREE_TO_EV


@dataclass(frozen=True)
class AtomicCharge:
    atom_index: int
    symbol: str
    charge: float
    kind: str = "Mulliken"


@dataclass(frozen=True)
class DipoleMoment:
    x: float
    y: float
    z: float
    unit: str = "Debye"

    @property
    def magnitude(self) -> float:
        return (self.x * self.x + self.y * self.y + self.z * self.z) ** 0.5


@dataclass(frozen=True)
class CalculationReaderDiagnostic:
    severity: str
    code: str
    message: str
    section: str = ""

    def to_metadata(self) -> Dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "section": self.section,
        }


@dataclass(frozen=True)
class CalculationResults:
    """Backend-neutral calculation-result model.

    This is the bridge from package-specific text parsers (Gaussian/xTB/PSI4/LAMMPS
    plus legacy/interchange readers) to Molevia's existing Molecule-based GUI.
    It deliberately stores plain Python data so it can live in ``Molecule.metadata``
    without adding Qt/VTK dependencies to core parsing code.
    """

    program: str
    source_path: str
    title: str = ""
    method: str = ""
    basis: str = ""
    charge: Optional[int] = None
    multiplicity: Optional[int] = None
    structures: Tuple[Molecule, ...] = ()
    energies: Tuple[CalculationEnergy, ...] = ()
    frequencies: Tuple[CalculationFrequency, ...] = ()
    orbitals: Tuple[CalculationOrbital, ...] = ()
    charges: Tuple[AtomicCharge, ...] = ()
    dipole: Optional[DipoleMoment] = None
    messages: Tuple[str, ...] = ()
    diagnostics: Tuple[CalculationReaderDiagnostic, ...] = ()
    raw: Dict[str, Any] = field(default_factory=dict)

    @property
    def program_id(self) -> str:
        return normalize_program_id(self.program)

    @property
    def program_display_name(self) -> str:
        cap = get_program(self.program_id)
        return cap.display_name if cap is not None else self.program

    def to_metadata(self) -> Dict[str, Any]:
        program_id = self.program_id
        overview = {
            "source_path": self.source_path,
            "file_name": Path(self.source_path).name,
            "program": self.program_display_name,
            "program_id": program_id,
            "method": self.method,
            "basis": self.basis,
            "charge": self.charge,
            "multiplicity": self.multiplicity,
            "structure_count": len(self.structures),
            "energy_count": len(self.energies),
            "frequency_count": len(self.frequencies),
            "orbital_count": len(self.orbitals),
            "diagnostic_count": len(self.diagnostics),
        }
        result = {
            "program": self.program_display_name,
            "program_id": program_id,
            "source_path": self.source_path,
            "title": self.title,
            "method": self.method,
            "basis": self.basis,
            "charge": self.charge,
            "multiplicity": self.multiplicity,
            "energies": [e.__dict__ for e in self.energies],
            "frequencies": [
                {
                    "index": f.index,
                    "frequency_cm1": f.frequency_cm1,
                    "ir_intensity": f.ir_intensity,
                    "raman_activity": f.raman_activity,
                    "reduced_mass": f.reduced_mass,
                    "force_constant": f.force_constant,
                    "displacements": [list(v) for v in f.displacements],
                }
                for f in self.frequencies
            ],
            "orbital_count": len(self.orbitals),
            "orbitals": [
                {
                    "index": o.index,
                    "energy_hartree": o.energy_hartree,
                    "energy_ev": o.energy_ev,
                    "occupation": o.occupation,
                    "spin": o.spin,
                    "symmetry": o.symmetry,
                }
                for o in self.orbitals
            ],
            "charges": [c.__dict__ for c in self.charges],
            "dipole_debye": None if self.dipole is None else {
                "x": self.dipole.x,
                "y": self.dipole.y,
                "z": self.dipole.z,
                "magnitude": self.dipole.magnitude,
            },
            "messages": list(self.messages),
            "diagnostics": [d.to_metadata() for d in self.diagnostics],
            "diagnostic_count": len(self.diagnostics),
        }
        return {"calculation_overview": overview, "calculation_result": result}

    def summary_text(self) -> str:
        lines = [f"Program: {self.program_display_name}", f"File: {Path(self.source_path).name}"]
        if self.method:
            lines.append(f"Method: {self.method}")
        if self.basis:
            lines.append(f"Basis: {self.basis}")
        if self.charge is not None or self.multiplicity is not None:
            lines.append(f"Charge/multiplicity: {self.charge if self.charge is not None else '?'} {self.multiplicity if self.multiplicity is not None else '?'}")
        if self.energies:
            latest = self.energies[-1]
            lines.append(f"Latest energy: {latest.energy_hartree:.12f} Eh")
        if self.frequencies:
            lines.append(f"Frequencies: {len(self.frequencies)} modes")
        if self.orbitals:
            occupied = [o for o in self.orbitals if o.occupation is not None and o.occupation > 1e-8]
            lines.append(f"Orbitals: {len(self.orbitals)} total, {len(occupied)} occupied-like")
        if self.charges:
            lines.append(f"Atomic charges: {len(self.charges)} {self.charges[0].kind if self.charges else ''}")
        if self.dipole is not None:
            lines.append(f"Dipole moment: ({self.dipole.x:.6f}, {self.dipole.y:.6f}, {self.dipole.z:.6f}) D, |mu|={self.dipole.magnitude:.6f} D")
        if self.messages:
            lines.append("")
            lines.append("Messages:")
            lines.extend(f"- {m}" for m in self.messages)
        if self.diagnostics:
            lines.append("")
            lines.append("Reader diagnostics:")
            lines.extend(f"- {d.severity.upper()} [{d.code}] {d.message}" for d in self.diagnostics)
        return "\n".join(lines).rstrip() + "\n"


def attach_calculation_results_metadata(mol: Molecule, results: CalculationResults, *, frame_index: int = 1) -> Molecule:
    """Attach a common calculation-result representation to a molecule."""

    mol.metadata.update(results.to_metadata())
    mol.metadata.setdefault("file_path", results.source_path)
    mol.metadata.setdefault("tree_kind", "calculation_step" if len(results.structures) > 1 else "calculation")
    mol.metadata.setdefault("job_type", results.program_display_name)
    mol.metadata.setdefault("program", results.program_display_name)
    mol.metadata.setdefault("program_id", results.program_id)
    mol.metadata.setdefault("calculation_sections", [])
    mol.metadata.setdefault("calculation_result_summary", results.summary_text())
    mol.metadata.setdefault("file_summary", results.summary_text())
    mol.metadata.setdefault("job_summary", results.summary_text())
    mol.metadata.setdefault("step_summary", results.summary_text())
    mol.metadata.setdefault("calculation_frame_index", int(frame_index))
    if results.energies:
        energy_idx = min(max(int(frame_index), 1), len(results.energies)) - 1
        mol.metadata["latest_energy_hartree"] = results.energies[energy_idx].energy_hartree
    if results.frequencies:
        mol.metadata["frequencies"] = [
            {
                "index": f.index,
                "frequency": f.frequency_cm1,
                "ir_intensity": f.ir_intensity,
                "raman_activity": f.raman_activity,
                "reduced_mass": f.reduced_mass,
                "force_constant": f.force_constant,
                "displacements": [list(v) for v in f.displacements],
                "summary": frequency_summary(f),
            }
            for f in results.frequencies
        ]
        mol.metadata["frequency_summary"] = frequencies_summary(results.frequencies)
    if results.orbitals:
        mol.metadata["orbital_analysis"] = {"orbitals": [orbital_to_metadata(o) for o in results.orbitals]}
    if results.charges:
        mol.metadata["mulliken_charges"] = [c.charge for c in results.charges]
        mol.metadata["charge_population_summary"] = charges_summary(results.charges)
    if results.dipole is not None:
        mol.metadata["dipole_moment_debye"] = {"x": results.dipole.x, "y": results.dipole.y, "z": results.dipole.z, "magnitude": results.dipole.magnitude}
        mol.metadata["dipole_moment_summary"] = f"Dipole moment / Debye\nX {results.dipole.x: .8f}\nY {results.dipole.y: .8f}\nZ {results.dipole.z: .8f}\nTotal {results.dipole.magnitude: .8f}\n"
    mol.metadata["calculation_reader_diagnostics"] = [d.to_metadata() for d in results.diagnostics]
    if results.messages:
        mol.metadata["calculation_messages_summary"] = "\n".join(results.messages)
    if results.diagnostics:
        mol.metadata["calculation_diagnostics_summary"] = "\n".join(
            f"{d.severity.upper()} [{d.code}] {d.message}" for d in results.diagnostics
        )
    mol.read_only = True
    return annotate_document_kind(mol, DocumentKind.CALCULATION)


def attach_results_to_frames(results: CalculationResults) -> List[Molecule]:
    frames: List[Molecule] = []
    total = max(1, len(results.structures))
    for i, mol in enumerate(results.structures, start=1):
        mol.metadata.setdefault("frame_index", i)
        mol.metadata.setdefault("frame_count", total)
        if total > 1:
            mol.metadata.setdefault("optimization_step", i)
            mol.metadata.setdefault("job_index", 1)
            mol.metadata.setdefault("job_type", "構造最適化")
        elif results.frequencies:
            mol.metadata.setdefault("job_type", "振動数計算")
        else:
            mol.metadata.setdefault("job_type", "エネルギー計算")
        attach_calculation_results_metadata(mol, results, frame_index=i)
        frames.append(mol)
    return frames


def calculation_result_from_molecule(mol: Molecule) -> Dict[str, Any]:
    return dict(mol.metadata.get("calculation_result") or {})


def orbital_to_metadata(orbital: CalculationOrbital) -> Dict[str, Any]:
    return {
        "index": orbital.index,
        "energy_hartree": orbital.energy_hartree,
        "energy_ev": orbital.energy_ev,
        "occupation": orbital.occupation,
        "spin": orbital.spin,
        "symmetry": orbital.symmetry,
    }


def frequency_summary(freq: CalculationFrequency) -> str:
    lines = [f"Mode {freq.index}", f"Frequency: {freq.frequency_cm1:.6f} cm^-1"]
    if freq.ir_intensity is not None:
        lines.append(f"IR intensity: {freq.ir_intensity:.6f}")
    if freq.raman_activity is not None:
        lines.append(f"Raman activity: {freq.raman_activity:.6f}")
    return "\n".join(lines)


def frequencies_summary(frequencies: Sequence[CalculationFrequency]) -> str:
    lines = ["Index     Frequency/cm^-1      IR intensity      Raman activity"]
    for f in frequencies:
        lines.append(
            f"{f.index:5d} {f.frequency_cm1:18.6f} "
            f"{'' if f.ir_intensity is None else f'{f.ir_intensity:16.6f}'} "
            f"{'' if f.raman_activity is None else f'{f.raman_activity:16.6f}'}"
        )
    return "\n".join(lines) + "\n"


def charges_summary(charges: Sequence[AtomicCharge]) -> str:
    lines = ["Index  Element       Charge"]
    for c in charges:
        lines.append(f"{c.atom_index + 1:5d}  {c.symbol:<7s} {c.charge:12.6f}")
    return "\n".join(lines) + "\n"


def infer_program_from_metadata(metadata: Dict[str, Any]) -> str:
    result = metadata.get("calculation_result") or {}
    overview = metadata.get("calculation_overview") or {}
    return str(result.get("program") or overview.get("program") or metadata.get("program") or "")
