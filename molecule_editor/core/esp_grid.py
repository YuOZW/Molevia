from __future__ import annotations

"""Lightweight electrostatic-potential grid estimation.

This is a visualization-oriented Coulomb estimate using atom point charges.  It
is intentionally separate from quantum-mechanical ESP generation; if a program
writes an ESP cube, that cube should be preferred.  The estimator is useful for
quick previews and surface-coloring workflows.
"""

from dataclasses import dataclass
from typing import Iterable, Literal, Optional, Sequence

import numpy as np

from molecule_editor.core.chem_annotations import ensure_annotations
from molecule_editor.core.models import Molecule
from molecule_editor.core.orbital_grid import GridMemoryEstimate, GridSpec, grid_memory_estimate, grid_points, grid_shape_for_molecule
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.native import native_module, record_native_call

ChargeSource = Literal["atom_charge", "mulliken", "npa", "formal_charge", "nuclear", "auto"]


class EspGridError(ValueError):
    pass


@dataclass(frozen=True)
class EspGridOptions:
    charge_source: ChargeSource = "auto"
    dielectric: float = 1.0
    softening: float = 0.20
    normalize: bool = False
    scale: float = 1.0

    def __post_init__(self) -> None:
        if float(self.dielectric) <= 0:
            raise ValueError("dielectric must be positive")
        if float(self.softening) <= 0:
            raise ValueError("softening must be positive")
        if self.charge_source not in {"atom_charge", "mulliken", "npa", "formal_charge", "nuclear", "auto"}:
            raise ValueError(f"unsupported charge_source: {self.charge_source}")


@dataclass(frozen=True)
class EspGridResult:
    grid: VolumeGrid
    charge_source: str
    scalar_range: tuple[float, float]
    memory_estimate: Optional[GridMemoryEstimate] = None
    note: str = "point-charge ESP estimate"


_SYMBOL_Z = {
    "H": 1, "He": 2, "Li": 3, "Be": 4, "B": 5, "C": 6, "N": 7, "O": 8, "F": 9, "Ne": 10,
    "Na": 11, "Mg": 12, "Al": 13, "Si": 14, "P": 15, "S": 16, "Cl": 17, "Ar": 18,
    "K": 19, "Ca": 20, "Br": 35, "I": 53,
}


def _formal_charges(mol: Molecule) -> np.ndarray:
    ann = ensure_annotations(mol)
    charges = np.zeros(len(mol.atoms), dtype=np.float64)
    for idx, props in enumerate(ann.atoms):
        if 0 <= int(idx) < len(charges):
            charges[int(idx)] = float(props.formal_charge)
    return charges


def _atom_charges(mol: Molecule) -> np.ndarray:
    return np.asarray([float(getattr(atom, "charge", 0.0) or 0.0) for atom in mol.atoms], dtype=np.float64)


def _nuclear_charges(mol: Molecule) -> np.ndarray:
    return np.asarray([float(_SYMBOL_Z.get(atom.symbol, 0)) for atom in mol.atoms], dtype=np.float64)


def _population_charges(mol: Molecule, name: str) -> np.ndarray:
    populations = dict((mol.metadata or {}).get("charge_populations") or {})
    values = populations.get(str(name))
    if values is None and str(name).lower() == "mulliken":
        values = (mol.metadata or {}).get("mulliken_charges")
    if values is None:
        return np.asarray([], dtype=np.float64)
    arr = np.asarray(values, dtype=np.float64).reshape(-1)
    if arr.size != len(mol.atoms):
        return np.asarray([], dtype=np.float64)
    return arr


def available_esp_charge_sources(mol: Molecule) -> tuple[str, ...]:
    if mol is None or not mol.atoms:
        return ()
    out = ["auto"]
    if _population_charges(mol, "Mulliken").size:
        out.append("mulliken")
    if _population_charges(mol, "NPA").size:
        out.append("npa")
    if float(np.max(np.abs(_atom_charges(mol)))) > 1.0e-12:
        out.append("atom_charge")
    if float(np.max(np.abs(_formal_charges(mol)))) > 1.0e-12:
        out.append("formal_charge")
    out.append("nuclear")
    return tuple(dict.fromkeys(out))


def atom_charges_for_esp(mol: Molecule, source: ChargeSource = "auto") -> tuple[np.ndarray, str]:
    if mol is None or not mol.atoms:
        raise EspGridError("molecule has no atoms")
    source = source or "auto"
    if source == "mulliken":
        charges = _population_charges(mol, "Mulliken")
        if not charges.size:
            raise EspGridError("Mulliken charges are not available")
        return charges, "mulliken"
    if source == "npa":
        charges = _population_charges(mol, "NPA")
        if not charges.size:
            raise EspGridError("NPA charges are not available")
        return charges, "npa"
    if source == "atom_charge":
        return _atom_charges(mol), "atom_charge"
    if source == "formal_charge":
        return _formal_charges(mol), "formal_charge"
    if source == "nuclear":
        return _nuclear_charges(mol), "nuclear"

    for name in ("Mulliken", "NPA"):
        charges = _population_charges(mol, name)
        if charges.size and float(np.max(np.abs(charges))) > 1.0e-12:
            return charges, name.lower()
    charges = _atom_charges(mol)
    if float(np.max(np.abs(charges))) > 1.0e-12:
        return charges, "atom_charge"
    charges = _formal_charges(mol)
    if float(np.max(np.abs(charges))) > 1.0e-12:
        return charges, "formal_charge"
    return _nuclear_charges(mol), "nuclear"


def _grid_template_for_esp(mol: Molecule, spec: GridSpec) -> VolumeGrid:
    lower, dims, spacing = grid_shape_for_molecule(mol, spec)
    nx, ny, nz = dims
    return VolumeGrid(
        dimensions=(int(nx), int(ny), int(nz)),
        origin=(float(lower[0]), float(lower[1]), float(lower[2])),
        axes=((spacing, 0.0, 0.0), (0.0, spacing, 0.0), (0.0, 0.0, spacing)),
        values=np.zeros(int(nx * ny * nz), dtype=np.float32),
        units="angstrom",
    )


def _evaluate_point_charge_esp_grid_python(
    coords: np.ndarray,
    charges: np.ndarray,
    points: np.ndarray,
    options: EspGridOptions,
    *,
    cancel_check=None,
) -> np.ndarray:
    values = np.zeros(points.shape[0], dtype=np.float64)
    eps2 = float(options.softening) ** 2
    denom_scale = float(options.dielectric)
    for q, xyz in zip(charges, coords):
        if cancel_check is not None and cancel_check():
            raise EspGridError("ESP grid generation cancelled")
        if abs(float(q)) < 1.0e-15:
            continue
        diff = points - xyz[None, :]
        r = np.sqrt(np.sum(diff * diff, axis=1) + eps2)
        values += float(q) / (denom_scale * r)
    values *= float(options.scale)
    return values


def evaluate_point_charge_esp_grid(
    mol: Molecule,
    spec: Optional[GridSpec] = None,
    options: Optional[EspGridOptions] = None,
    *,
    cancel_check=None,
) -> EspGridResult:
    spec = spec or GridSpec(spacing=0.35, padding=3.0, max_axis_points=72, normalize=False)
    options = options or EspGridOptions()
    charges, source = atom_charges_for_esp(mol, options.charge_source)
    coords = np.asarray([[a.x, a.y, a.z] for a in mol.atoms], dtype=np.float64)
    template = _grid_template_for_esp(mol, spec)
    estimate = grid_memory_estimate(mol, spec, n_basis=0)
    native = native_module()
    if native is not None and cancel_check is None:
        try:
            values = native.esp_point_charges_grid(
                coords,
                charges,
                np.asarray(template.origin, dtype=np.float64),
                np.asarray(template.axes, dtype=np.float64),
                np.asarray(template.dimensions, dtype=np.int64),
                float(options.softening),
                float(options.dielectric),
                float(options.scale),
            )
            record_native_call("esp_point_charges_grid", "native")
        except Exception:
            record_native_call("esp_point_charges_grid", "error_fallback")
            values = None
    else:
        if native is None:
            record_native_call("esp_point_charges_grid", "fallback")
        values = None
    if values is None:
        template, pts = grid_points(mol, spec)
        values = _evaluate_point_charge_esp_grid_python(coords, charges, pts, options, cancel_check=cancel_check)
    if options.normalize:
        max_abs = float(np.max(np.abs(values))) if values.size else 0.0
        if max_abs > 1.0e-15:
            values = values / max_abs
    grid = VolumeGrid(
        dimensions=template.dimensions,
        origin=template.origin,
        axes=template.axes,
        values=values.astype(np.float32),
        units=template.units,
    )
    note = "point-charge ESP estimate; prefer program-generated ESP cube for quantitative analysis"
    return EspGridResult(grid=grid, charge_source=source, scalar_range=grid.scalar_range, memory_estimate=estimate, note=note)
