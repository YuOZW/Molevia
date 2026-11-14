from __future__ import annotations

"""MO, electron-density, and spin-density grid generation.

This module performs the numerical work in core without importing Qt or VTK.
Rendering code converts ``VolumeGrid`` to VTK only at the boundary.
"""

from collections import OrderedDict
from dataclasses import dataclass, replace
import hashlib
from threading import RLock
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from molecule_editor.core.gto_basis import (
    GTOBasisError,
    build_gto_basis_from_fchk,
    density_matrix_from_fchk,
    orbital_coefficients_from_fchk,
)
from molecule_editor.core.gto_eval import evaluate_mo_grid_values, evaluate_mo_values, evaluate_quadratic_grid_values, evaluate_quadratic_form_values
from molecule_editor.core.gto_eval import evaluate_occupied_density_grid_values
from molecule_editor.core.models import Molecule
from molecule_editor.core.performance import perf_span
from molecule_editor.core.volumetric import VolumeGrid

CancelCheck = Optional[Callable[[], bool]]
ProgressCallback = Optional[Callable[[float, str], None]]


# MO isovalues are a display-relative quantity, but their reference must not
# depend on the quality-specific display grid.  Keep a small process-local LRU
# because GUI requests operate on detached molecule snapshots.
_MO_NORMALIZATION_TARGET_ABS = 0.08
_MO_NORMALIZATION_CACHE_MAX_ENTRIES = 32
_MO_NORMALIZATION_CACHE: OrderedDict[tuple[int, bytes], float] = OrderedDict()
_MO_NORMALIZATION_CACHE_LOCK = RLock()
_MO_NORMALIZATION_PROBE_OFFSETS = np.linspace(-0.60, 0.60, 5, dtype=np.float64)


class OrbitalGridError(ValueError):
    """Raised when exact GTO grid generation cannot be performed."""


@dataclass(frozen=True)
class GridSpec:
    spacing: float = 0.35
    padding: float = 3.0
    max_axis_points: int = 72
    max_voxels: int = 2_000_000
    normalize: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "spacing", max(0.05, float(self.spacing)))
        object.__setattr__(self, "padding", max(0.1, float(self.padding)))
        object.__setattr__(self, "max_axis_points", max(8, int(self.max_axis_points)))
        object.__setattr__(self, "max_voxels", max(512, int(self.max_voxels)))


@dataclass(frozen=True)
class GridMemoryEstimate:
    dimensions: Tuple[int, int, int]
    voxels: int
    scalar_bytes: int
    basis_matrix_chunk_bytes: int
    message: str


@dataclass(frozen=True)
class EvaluatedGridResult:
    grid: VolumeGrid
    kind: str
    label: str
    is_exact: bool = True
    scalar_range: Tuple[float, float] = (0.0, 0.0)
    memory_estimate: Optional[GridMemoryEstimate] = None
    scalar_units: str = "relative"
    quantitative: bool = False


def _molecule_bounds(mol: Molecule, padding: float) -> Tuple[np.ndarray, np.ndarray]:
    if mol is None or not mol.atoms:
        raise OrbitalGridError("分子がありません。")
    coords = np.asarray([[a.x, a.y, a.z] for a in mol.atoms], dtype=np.float64)
    lower = coords.min(axis=0) - float(padding)
    upper = coords.max(axis=0) + float(padding)
    return lower, upper


def grid_shape_for_molecule(mol: Molecule, spec: GridSpec) -> Tuple[np.ndarray, Tuple[int, int, int], float]:
    lower, upper = _molecule_bounds(mol, spec.padding)
    lengths = np.maximum(upper - lower, spec.spacing)
    spacing = float(spec.spacing)
    dims = np.ceil(lengths / spacing).astype(int) + 1
    scale_axis = max(1.0, float(dims.max()) / float(spec.max_axis_points))
    scale_voxels = max(1.0, (float(np.prod(np.maximum(dims, 1))) / float(spec.max_voxels)) ** (1.0 / 3.0))
    scale = max(scale_axis, scale_voxels)
    if scale > 1.0:
        spacing *= scale
        dims = np.ceil(lengths / spacing).astype(int) + 1
    dims = np.maximum(dims, 2)
    return lower, tuple(int(v) for v in dims), float(spacing)


def density_grid_spec_for_molecule(mol: Molecule, spec: GridSpec) -> GridSpec:
    """Keep density quality choices on one grid once the safety caps engage.

    A High density request is the most sensitive probe of the per-axis and
    voxel caps.  If that request must be coarsened, using Medium/Low requested
    spacings produces different *effective* grids for the same physical
    isovalue.  On large structures that discontinuity can visibly alter an
    isosurface.  Use High's cap-constrained spacing for every density quality
    in that case; below the cap, the normal quality-specific spacing remains.
    """

    reference_spacing = 0.25
    reference = replace(spec, spacing=reference_spacing)
    _lower, _dims, constrained_spacing = grid_shape_for_molecule(mol, reference)
    if constrained_spacing <= reference_spacing * 1.0001:
        return spec
    return replace(spec, spacing=constrained_spacing)


def grid_memory_estimate(mol: Molecule, spec: GridSpec, n_basis: int = 0, chunk_size: int = 50000) -> GridMemoryEstimate:
    _lower, dims, _spacing = grid_shape_for_molecule(mol, spec)
    voxels = int(dims[0] * dims[1] * dims[2])
    scalar_bytes = voxels * 4
    basis_bytes = max(1, min(voxels, int(chunk_size))) * max(1, int(n_basis)) * 8
    mib = (scalar_bytes + basis_bytes) / (1024 * 1024)
    msg = f"grid={dims[0]}x{dims[1]}x{dims[2]} voxels={voxels:,}, work≈{mib:.1f} MiB"
    return GridMemoryEstimate(dims, voxels, scalar_bytes, basis_bytes, msg)




def grid_template(mol: Molecule, spec: GridSpec) -> VolumeGrid:
    lower, dims, spacing = grid_shape_for_molecule(mol, spec)
    nx, ny, nz = dims
    return VolumeGrid(
        dimensions=dims,
        origin=(float(lower[0]), float(lower[1]), float(lower[2])),
        axes=((spacing, 0.0, 0.0), (0.0, spacing, 0.0), (0.0, 0.0, spacing)),
        values=np.zeros(int(nx * ny * nz), dtype=np.float32),
        units="angstrom",
    )


def molecular_orbital_grid_template(mol: Molecule, spec: GridSpec) -> VolumeGrid:
    """Build an MO grid whose endpoints stay fixed across quality choices."""

    lower, dims, _spacing = grid_shape_for_molecule(mol, spec)
    nx, ny, nz = dims
    _lower, upper = _molecule_bounds(mol, spec.padding)
    # ``ceil`` gives enough samples, but retaining its nominal interval would
    # make a Low-quality grid extend up to one coarse voxel past this bound.
    axis_steps = (upper - lower) / np.maximum(np.asarray(dims, dtype=np.float64) - 1.0, 1.0)
    return VolumeGrid(
        dimensions=dims,
        origin=(float(lower[0]), float(lower[1]), float(lower[2])),
        axes=(
            (float(axis_steps[0]), 0.0, 0.0),
            (0.0, float(axis_steps[1]), 0.0),
            (0.0, 0.0, float(axis_steps[2])),
        ),
        values=np.zeros(int(nx * ny * nz), dtype=np.float32),
        units="angstrom",
    )


def grid_points(mol: Molecule, spec: GridSpec) -> Tuple[VolumeGrid, np.ndarray]:
    empty = grid_template(mol, spec)
    nx, ny, nz = empty.dimensions
    origin = np.asarray(empty.origin, dtype=np.float64)
    axes = np.asarray(empty.axes, dtype=np.float64)
    xs = np.arange(nx, dtype=np.float64)
    ys = np.arange(ny, dtype=np.float64)
    zs = np.arange(nz, dtype=np.float64)
    xg, yg, zg = np.meshgrid(xs, ys, zs, indexing="ij")
    pts = (
        origin[None, :]
        + xg.ravel(order="C")[:, None] * axes[0][None, :]
        + yg.ravel(order="C")[:, None] * axes[1][None, :]
        + zg.ravel(order="C")[:, None] * axes[2][None, :]
    )
    return empty, pts


def _normalize_values(values: np.ndarray, target_abs: float) -> np.ndarray:
    arr = np.asarray(values, dtype=np.float64)
    max_abs = float(np.max(np.abs(arr))) if arr.size else 0.0
    if max_abs > 1.0e-14:
        arr = arr / max_abs * float(target_abs)
    return arr.astype(np.float32)


def molecular_orbital_normalization_probe_points(mol: Molecule, *, atom_limit: Optional[int] = None) -> np.ndarray:
    """Return a small, quality-independent probe set around MO basis centers.

    The fixed 5x5x5 local stencil samples both s-like maxima and the displaced
    lobes of p/d functions.  It is deliberately independent of display-grid
    spacing, so an isovalue such as 0.01 has one meaning for High, Medium, and
    Low quality.  It is far cheaper than evaluating a second full High grid.
    """

    atoms = list(mol.atoms[:atom_limit]) if atom_limit is not None else list(mol.atoms)
    if not atoms:
        return np.empty((0, 3), dtype=np.float64)
    centers = np.asarray([[atom.x, atom.y, atom.z] for atom in atoms], dtype=np.float64)
    offsets = np.stack(np.meshgrid(
        _MO_NORMALIZATION_PROBE_OFFSETS,
        _MO_NORMALIZATION_PROBE_OFFSETS,
        _MO_NORMALIZATION_PROBE_OFFSETS,
        indexing="ij",
    ), axis=-1).reshape((-1, 3))
    return (centers[:, None, :] + offsets[None, :, :]).reshape((-1, 3))


def _mo_normalization_cache_key(basis: Any, coefficients: Sequence[float]) -> tuple[int, bytes]:
    coeff = np.ascontiguousarray(np.asarray(coefficients, dtype=np.float64))
    # The frozen basis includes primitive exponents, contractions and centers;
    # the coefficient digest separates orbitals sharing that basis.
    return hash(basis), hashlib.blake2b(coeff.view(np.uint8), digest_size=16).digest()


def molecular_orbital_normalization_reference(
    mol: Molecule,
    basis: Any,
    coefficients: Sequence[float],
    *,
    cancel_check: CancelCheck = None,
) -> float:
    """Return one cached amplitude reference for an MO, independent of quality."""

    key = _mo_normalization_cache_key(basis, coefficients)
    with _MO_NORMALIZATION_CACHE_LOCK:
        cached = _MO_NORMALIZATION_CACHE.get(key)
        if cached is not None:
            _MO_NORMALIZATION_CACHE.move_to_end(key)
            return cached

    points = molecular_orbital_normalization_probe_points(mol)
    values = evaluate_mo_values(basis, coefficients, points, cancel_check=cancel_check)
    reference = float(np.max(np.abs(values))) if values.size else 0.0
    with _MO_NORMALIZATION_CACHE_LOCK:
        _MO_NORMALIZATION_CACHE[key] = reference
        _MO_NORMALIZATION_CACHE.move_to_end(key)
        while len(_MO_NORMALIZATION_CACHE) > _MO_NORMALIZATION_CACHE_MAX_ENTRIES:
            _MO_NORMALIZATION_CACHE.popitem(last=False)
    return reference


def _with_values(template: VolumeGrid, values: np.ndarray) -> VolumeGrid:
    return VolumeGrid(
        dimensions=template.dimensions,
        origin=template.origin,
        axes=template.axes,
        values=np.asarray(values, dtype=np.float32).reshape(-1),
        units=template.units,
    )


def evaluate_molecular_orbital_grid(
    mol: Molecule,
    orbital: Dict[str, Any],
    spec: Optional[GridSpec] = None,
    *,
    progress: ProgressCallback = None,
    cancel_check: CancelCheck = None,
) -> EvaluatedGridResult:
    spec = spec or GridSpec()
    try:
        with perf_span("mo.basis_prepare"):
            basis = build_gto_basis_from_fchk(mol)
            coeff = orbital_coefficients_from_fchk(mol, orbital, basis)
    except Exception as exc:
        raise OrbitalGridError(str(exc)) from exc
    if progress:
        progress(0.05, "GTO basis metadata loaded")
    estimate = grid_memory_estimate(mol, spec, n_basis=basis.n_functions)
    template = molecular_orbital_grid_template(mol, spec)
    if progress:
        progress(0.20, estimate.message)
    values = evaluate_mo_grid_values(basis, coeff.coefficients, template.origin, template.axes, template.dimensions, cancel_check=cancel_check)
    if spec.normalize:
        reference = molecular_orbital_normalization_reference(
            mol,
            basis,
            coeff.coefficients,
            cancel_check=cancel_check,
        )
        # Never normalize to this quality's sampled maximum.  Doing so made a
        # fixed UI isovalue (notably 0.01) select a different physical contour
        # every time the user switched High/Medium/Low.
        values = _normalize_values(values, _MO_NORMALIZATION_TARGET_ABS) if reference <= 1.0e-14 else (
            np.asarray(values, dtype=np.float64) / reference * _MO_NORMALIZATION_TARGET_ABS
        ).astype(np.float32)
    else:
        values = np.asarray(values, dtype=np.float32)
    grid = _with_values(template, values)
    rank = str(orbital.get("rank") or f"MO {orbital.get('index', coeff.index)}")
    spin = str(orbital.get("spin_label") or orbital.get("spin") or "").strip()
    label = f"{spin} {rank} / exact GTO".strip()
    if progress:
        progress(1.0, "GTO orbital grid complete")
    return EvaluatedGridResult(
        grid=grid,
        kind="molecular_orbital",
        label=label,
        is_exact=True,
        scalar_range=grid.scalar_range,
        memory_estimate=estimate,
        scalar_units="relative orbital amplitude" if spec.normalize else "orbital amplitude",
        quantitative=False,
    )


def _density_from_occupied_mos(mol: Molecule, template: VolumeGrid, kind: str, cancel_check: CancelCheck = None) -> Optional[np.ndarray]:
    fchk = mol.metadata.get("fchk") or {}
    fields = fchk.get("fields") or {}
    basis = build_gto_basis_from_fchk(mol)
    analysis = mol.metadata.get("orbital_analysis")
    if analysis is None:
        analysis = {}
    if getattr(analysis, "molevia_lazy_dict", False) and not getattr(analysis, "is_resolved", False):
        from molecule_editor.core.gaussian_lazy import resolve_gaussian_detail_payload
        analysis = resolve_gaussian_detail_payload(analysis, detail="orbital_grid_density", section="orbital_analysis")
    orbitals = list(fchk.get("orbitals") or (analysis.get("orbitals") if isinstance(analysis, dict) else []) or [])
    if not orbitals:
        return None
    coefficients: list[np.ndarray] = []
    weights: list[float] = []
    for orbital in orbitals:
        occupation = float(orbital.get("occupation") or 0.0)
        if kind == "spin_density":
            spin = str(orbital.get("spin") or "").lower()
            if spin.startswith("beta") or orbital.get("spin_label") == "β":
                weight = -abs(occupation)
            elif spin.startswith("alpha") or orbital.get("spin_label") == "α":
                weight = abs(occupation)
            else:
                weight = 0.0
        else:
            weight = occupation
        if abs(weight) < 1.0e-12:
            continue
        coeff = orbital_coefficients_from_fchk(mol, orbital, basis)
        coefficients.append(np.asarray(coeff.coefficients, dtype=np.float64))
        weights.append(weight)
    if not coefficients:
        return None
    return evaluate_occupied_density_grid_values(
        basis,
        np.asarray(coefficients, dtype=np.float64),
        np.asarray(weights, dtype=np.float64),
        template.origin,
        template.axes,
        template.dimensions,
        cancel_check=cancel_check,
    )


def evaluate_density_grid(
    mol: Molecule,
    density_kind: str = "electron_density",
    spec: Optional[GridSpec] = None,
    *,
    preserve_physical_units: bool = True,
    progress: ProgressCallback = None,
    cancel_check: CancelCheck = None,
) -> EvaluatedGridResult:
    """Evaluate an exact GTO electron/spin density grid.

    Density values are physical scalar values by default.  ``GridSpec.normalize``
    remains a molecular-orbital display option and is intentionally ignored for
    density while ``preserve_physical_units`` is true.  The compatibility escape
    hatch can still reproduce the pre-1.3.17 display-normalized density when a
    legacy caller explicitly passes ``preserve_physical_units=False``.
    """
    kind = str(density_kind or "electron_density")
    if kind not in {"electron_density", "spin_density"}:
        raise OrbitalGridError(f"unsupported density kind: {density_kind}")
    spec = density_grid_spec_for_molecule(mol, spec or GridSpec())
    try:
        basis = build_gto_basis_from_fchk(mol)
    except Exception as exc:
        raise OrbitalGridError(str(exc)) from exc
    estimate = grid_memory_estimate(mol, spec, n_basis=basis.n_functions, chunk_size=20000)
    template = grid_template(mol, spec)
    if progress:
        progress(0.20, estimate.message)
    matrix = density_matrix_from_fchk(mol, basis, kind)
    if matrix is not None:
        values = evaluate_quadratic_grid_values(basis, matrix, template.origin, template.axes, template.dimensions, cancel_check=cancel_check)
    else:
        values = _density_from_occupied_mos(mol, template, kind, cancel_check=cancel_check)
        if values is None:
            raise OrbitalGridError("FCHK does not contain density matrix or usable occupied MO coefficients")
    # Electron density should be nonnegative up to numerical noise.  Do not
    # normalize exact density to a sampled grid maximum: that made a fixed
    # isovalue represent a different physical density at each quality level.
    if kind == "electron_density":
        values = np.maximum(values, 0.0)
        legacy_target = 0.12
        label = "電子密度 / exact GTO [e/bohr^3]"
    else:
        legacy_target = 0.08
        label = "スピン密度 / exact GTO [e/bohr^3]"
    if preserve_physical_units:
        values = np.asarray(values, dtype=np.float32)
        scalar_units = "e/bohr^3"
        quantitative = True
    elif spec.normalize:
        values = _normalize_values(values, legacy_target)
        scalar_units = "relative"
        quantitative = False
    else:
        values = np.asarray(values, dtype=np.float32)
        scalar_units = "e/bohr^3"
        quantitative = True
    grid = _with_values(template, values)
    if progress:
        progress(1.0, "GTO density grid complete")
    return EvaluatedGridResult(
        grid=grid,
        kind=kind,
        label=label,
        is_exact=True,
        scalar_range=grid.scalar_range,
        memory_estimate=estimate,
        scalar_units=scalar_units,
        quantitative=quantitative,
    )
