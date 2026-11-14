from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import molecule_editor.vtk_minimal as vtk

from molecule_editor.core.models import CubeData, Molecule
from molecule_editor.core.performance import perf_span
from molecule_editor.core.orbital_grid import (
    GridSpec,
    density_grid_spec_for_molecule,
    evaluate_density_grid,
    evaluate_molecular_orbital_grid,
    molecular_orbital_normalization_probe_points,
)
from molecule_editor.core.orbital_display_defaults import (
    DEFAULT_ISOVALUE_BY_DATA_KIND,
    DENSITY_SCALAR_UNITS,
)
from molecule_editor.rendering.volume import volume_grid_to_vtk_image
from molecule_editor.core.fchk import (
    _ATOMIC_NUMBER_TO_SYMBOL,
    _extract_atom_weights_from_coefficients,
)

def _deterministic_atom_weights(mol: Molecule, orbital: Dict[str, Any]) -> List[float]:
    index = int(orbital.get("index") or 1)
    spin_shift = 0.37 if orbital.get("spin") == "Beta" else 0.0
    weights: List[float] = []
    for i, atom in enumerate(mol.atoms):
        symbol_factor = (sum(ord(c) for c in atom.symbol) % 13 + 1) / 13.0
        phase = (i + 1) * (index + 0.5) * 0.61803398875 + spin_shift
        weight = math.sin(phase) * (0.45 + 0.55 * symbol_factor)
        weights.append(weight)
    return weights


def _fallback_orbital_values(
    mol: Molecule,
    orbital: Dict[str, Any],
    points: np.ndarray,
    weights: Sequence[float],
    atom_limit: int,
) -> np.ndarray:
    """Evaluate the deterministic fallback field at arbitrary coordinates."""

    pts = np.asarray(points, dtype=np.float64).reshape((-1, 3))
    values = np.zeros(pts.shape[0], dtype=np.float64)
    rank_index = int(orbital.get("index") or 1)
    for atom_i, atom in enumerate(mol.atoms[:max(1, int(atom_limit))]):
        weight = float(weights[atom_i]) if atom_i < len(weights) else 0.0
        if abs(weight) < 1.0e-10:
            continue
        dx = pts[:, 0] - float(atom.x)
        dy = pts[:, 1] - float(atom.y)
        dz = pts[:, 2] - float(atom.z)
        r2 = dx * dx + dy * dy + dz * dz
        sigma = 0.55 + 0.08 * ((atom_i + rank_index) % 5)
        theta = (atom_i + 1) * (rank_index + 2) * 0.7978845608
        direction = np.asarray([
            math.cos(theta),
            math.sin(theta * 1.37),
            math.cos(theta * 0.73 + 0.4),
        ], dtype=np.float64)
        direction /= float(np.linalg.norm(direction)) or 1.0
        nodal = (direction[0] * dx + direction[1] * dy + direction[2] * dz) / max(sigma, 1.0e-6)
        values += weight * (0.65 + 0.35 * nodal) * np.exp(-r2 / (2.0 * sigma * sigma))
    return values


def _resample_image(image: vtk.vtkImageData, factors: Sequence[float], method: str = "linear") -> vtk.vtkImageData:
    """Upsample a coarse preview grid for smoother isosurfaces.

    ``linear`` is the safest VTK path.  ``cubic`` uses VTK's cubic image
    interpolation when available.  ``cubic_smooth`` additionally applies a light
    Gaussian smoothing pass after cubic interpolation to reduce faceting in the
    placeholder orbital field.
    """
    fx, fy, fz = [max(1.0, float(v)) for v in list(factors)[:3]]
    if max(fx, fy, fz) <= 1.0001:
        return image

    method_key = str(method or "linear").lower()
    resample = vtk.vtkImageResample()
    resample.SetInputData(image)
    for axis, factor in enumerate((fx, fy, fz)):
        resample.SetAxisMagnificationFactor(axis, float(factor))

    if method_key in {"nearest", "nearest_neighbor", "最近傍"} and hasattr(resample, "SetInterpolationModeToNearestNeighbor"):
        resample.SetInterpolationModeToNearestNeighbor()
    elif method_key in {"cubic", "cubic_smooth", "spline", "三次"} and hasattr(resample, "SetInterpolationModeToCubic"):
        resample.SetInterpolationModeToCubic()
    elif hasattr(resample, "SetInterpolationModeToLinear"):
        resample.SetInterpolationModeToLinear()
    resample.Update()

    out = vtk.vtkImageData()
    out.DeepCopy(resample.GetOutput())

    if method_key in {"cubic_smooth", "smooth", "gaussian"} and hasattr(vtk, "vtkImageGaussianSmooth"):
        smoother = vtk.vtkImageGaussianSmooth()
        smoother.SetInputData(out)
        # A very small smoothing radius preserves nodal surfaces while removing
        # blockiness from coarse preview grids.
        if hasattr(smoother, "SetStandardDeviations"):
            smoother.SetStandardDeviations(0.45, 0.45, 0.45)
        if hasattr(smoother, "SetRadiusFactors"):
            smoother.SetRadiusFactors(1.0, 1.0, 1.0)
        smoother.Update()
        smoothed = vtk.vtkImageData()
        smoothed.DeepCopy(smoother.GetOutput())
        out = smoothed

    out.Modified()
    return out


def _should_interpolate(
    interpolation_factor: int,
    interpolation_enabled: Optional[bool],
) -> bool:
    legacy_interp = max(1, min(4, int(round(float(interpolation_factor or 1)))))
    return bool(legacy_interp > 1 if interpolation_enabled is None else interpolation_enabled)


def _resample_exact_image_if_requested(
    image: vtk.vtkImageData,
    *,
    interpolation_factor: int = 1,
    interpolation_enabled: Optional[bool] = None,
    interpolation_method: str = "linear",
    interpolation_grid_spacing: Optional[float] = None,
    interpolation_max_axis_points: Optional[int] = None,
) -> Tuple[vtk.vtkImageData, Tuple[float, float], Tuple[float, float, float]]:
    """Apply the MO-analysis interpolation controls to an exact GTO grid.

    Stage 6 added exact GTO evaluation before the legacy preview-grid path.
    That early return accidentally bypassed the interpolation UI, so the
    checkbox had no effect whenever FCHK coefficients/density matrices were
    available.  This helper keeps the exact evaluation grid as the coarse field
    and resamples only the display/save image, matching the legacy preview path.
    """
    scalars = image.GetPointData().GetScalars() if image is not None else None
    if image is None or scalars is None:
        return image, (0.0, 0.0), (1.0, 1.0, 1.0)

    interp_enabled = _should_interpolate(interpolation_factor, interpolation_enabled)
    if not interp_enabled:
        rng = scalars.GetRange()
        return image, (float(rng[0]), float(rng[1])), (1.0, 1.0, 1.0)

    dims = np.asarray(image.GetDimensions(), dtype=np.float64)
    spacing_values = [float(v) for v in image.GetSpacing()]
    finite_spacing = [abs(v) for v in spacing_values if abs(v) > 1.0e-12]
    current_spacing = max(finite_spacing) if finite_spacing else 1.0

    legacy_interp = max(1, min(4, int(round(float(interpolation_factor or 1)))))
    if interpolation_grid_spacing is None:
        target_spacing = max(0.05, current_spacing / float(legacy_interp))
        target_max_points = max(24, min(240, int(max(dims.max(), 1.0) * float(legacy_interp))))
    else:
        target_spacing = max(0.05, float(interpolation_grid_spacing))
        target_max_points = max(24, min(240, int(interpolation_max_axis_points if interpolation_max_axis_points is not None else max(dims.max(), 1.0))))

    target_factor_by_spacing = max(1.0, current_spacing / max(target_spacing, 1.0e-6))
    target_factor_by_points = max(1.0, float(target_max_points) / max(1.0, float(dims.max())))
    uniform_factor = max(1.0, min(target_factor_by_spacing, target_factor_by_points))
    factors = (uniform_factor, uniform_factor, uniform_factor)
    if uniform_factor > 1.0001:
        with perf_span("mo.interpolate", factors=factors, method=str(interpolation_method or "linear")):
            image = _resample_image(image, factors, interpolation_method)
        scalars = image.GetPointData().GetScalars()
    rng = scalars.GetRange() if scalars is not None else (0.0, 0.0)
    return image, (float(rng[0]), float(rng[1])), factors


def make_fchk_orbital_preview_cube(
    mol: Molecule,
    orbital: Dict[str, Any],
    *,
    grid_spacing: float = 0.35,
    padding: float = 3.0,
    max_axis_points: int = 72,
    atom_limit: int = 350,
    interpolation_factor: int = 1,
    interpolation_enabled: Optional[bool] = None,
    interpolation_method: str = "linear",
    interpolation_grid_spacing: Optional[float] = None,
    interpolation_max_axis_points: Optional[int] = None,
) -> CubeData:
    """Create a deterministic placeholder MO scalar field from FCHK metadata.

    The generated field is suitable for interactively testing the Molevia MO UI.
    It intentionally does not claim to be an exact Gaussian orbital evaluation;
    all source data needed for a later exact implementation is preserved in
    Molecule.metadata["fchk"].
    """
    if mol is None or not mol.atoms:
        raise ValueError("分子がありません。")

    # Stage 6: prefer exact FCHK GTO evaluation when the loaded FCHK contains
    # shell metadata and MO coefficients.  Keep the legacy deterministic field
    # below as a safe fallback for incomplete/unsupported FCHK files.
    try:
        spec = GridSpec(spacing=grid_spacing, padding=padding, max_axis_points=max_axis_points)
        result = evaluate_molecular_orbital_grid(mol, orbital, spec)
        scalar_name = "fchk_mo_exact"
        with perf_span("mo.grid_to_vtk", dimensions=result.grid.dimensions):
            image = volume_grid_to_vtk_image(result.grid, scalar_name=scalar_name)
        image, scalar_range, factors = _resample_exact_image_if_requested(
            image,
            interpolation_factor=interpolation_factor,
            interpolation_enabled=interpolation_enabled,
            interpolation_method=interpolation_method,
            interpolation_grid_spacing=interpolation_grid_spacing,
            interpolation_max_axis_points=interpolation_max_axis_points,
        )
        label = result.label
        if result.memory_estimate is not None:
            label = f"{label} / {result.memory_estimate.dimensions[0]}x{result.memory_estimate.dimensions[1]}x{result.memory_estimate.dimensions[2]}"
        if max(factors) > 1.0001:
            label = f"{label} / 補完:{interpolation_method or 'linear'} x{max(factors):.2g}"
        return CubeData(
            path=f"fchk-exact://{Path(mol.path).name}/{orbital.get('rank') or orbital.get('index')}",
            image=image,
            scalar_range=scalar_range,
            kind="molecular_orbital",
            label=label,
            grid=result.grid,
        )
    except Exception as exact_exc:
        fchk = mol.metadata.setdefault("fchk", {})
        fchk["last_exact_gto_error"] = str(exact_exc)

    requested_spacing = max(0.10, float(grid_spacing))
    legacy_interp = max(1, min(4, int(round(float(interpolation_factor or 1)))))
    interp_enabled = bool(legacy_interp > 1 if interpolation_enabled is None else interpolation_enabled)
    pad = max(0.5, float(padding))

    # New UI: ``grid_spacing`` / ``max_axis_points`` define the coarse field
    # evaluation grid.  ``interpolation_grid_spacing`` /
    # ``interpolation_max_axis_points`` define the final display/save grid.
    # Legacy UI: interpolation_factor>1 meant "treat grid_spacing as final and
    # evaluate on a coarser grid".  Preserve that path when no explicit final
    # grid settings are supplied.
    if interp_enabled and interpolation_grid_spacing is None:
        spacing = requested_spacing * float(legacy_interp)
        final_target_spacing = requested_spacing
        final_max_points = max(24, min(240, int(max_axis_points)))
        max_points = max(12, int(math.ceil(final_max_points / float(legacy_interp))))
    else:
        spacing = requested_spacing
        final_target_spacing = max(0.05, float(interpolation_grid_spacing if interpolation_grid_spacing is not None else requested_spacing))
        final_max_points = max(24, min(240, int(interpolation_max_axis_points if interpolation_max_axis_points is not None else max_axis_points)))
        max_points = max(12, min(160, int(max_axis_points)))

    coords = np.asarray([[a.x, a.y, a.z] for a in mol.atoms], dtype=np.float64)
    lower = coords.min(axis=0) - pad
    upper = coords.max(axis=0) + pad
    lengths = np.maximum(upper - lower, spacing)
    dims = np.ceil(lengths / spacing).astype(int) + 1
    scale = max(float(dims.max()) / float(max_points), 1.0)
    if scale > 1.0:
        spacing *= scale
        dims = np.ceil(lengths / spacing).astype(int) + 1
    dims = np.maximum(dims, 3)
    nx, ny, nz = [int(x) for x in dims]

    # Keep the fallback preview on the same requested bounds at every quality.
    # ``ceil`` selected the point count above; using the nominal spacing here
    # would make Low extend one coarse voxel farther than High.
    axis_steps = (upper - lower) / np.maximum(dims.astype(np.float64) - 1.0, 1.0)
    xs = lower[0] + np.arange(nx, dtype=np.float64) * axis_steps[0]
    ys = lower[1] + np.arange(ny, dtype=np.float64) * axis_steps[1]
    zs = lower[2] + np.arange(nz, dtype=np.float64) * axis_steps[2]
    xg, yg, zg = np.meshgrid(xs, ys, zs, indexing="ij")
    values = np.zeros((nx, ny, nz), dtype=np.float32)

    weights = _extract_atom_weights_from_coefficients(mol, orbital) or _deterministic_atom_weights(mol, orbital)
    if len(weights) < len(mol.atoms):
        weights = list(weights) + [0.0] * (len(mol.atoms) - len(weights))

    rank_index = int(orbital.get("index") or 1)
    atoms_iter = list(enumerate(mol.atoms[:max(1, int(atom_limit))]))
    for atom_i, atom in atoms_iter:
        weight = float(weights[atom_i])
        if abs(weight) < 1.0e-10:
            continue
        dx = xg - float(atom.x)
        dy = yg - float(atom.y)
        dz = zg - float(atom.z)
        r2 = dx * dx + dy * dy + dz * dz
        sigma = 0.55 + 0.08 * ((atom_i + rank_index) % 5)
        theta = (atom_i + 1) * (rank_index + 2) * 0.7978845608
        direction = np.asarray([
            math.cos(theta),
            math.sin(theta * 1.37),
            math.cos(theta * 0.73 + 0.4),
        ], dtype=np.float64)
        norm = float(np.linalg.norm(direction)) or 1.0
        direction /= norm
        nodal = (direction[0] * dx + direction[1] * dy + direction[2] * dz) / max(sigma, 1.0e-6)
        gaussian = np.exp(-r2 / (2.0 * sigma * sigma))
        values += (weight * (0.65 + 0.35 * nodal) * gaussian).astype(np.float32)

    probe_points = molecular_orbital_normalization_probe_points(mol, atom_limit=max(1, int(atom_limit)))
    reference_values = _fallback_orbital_values(mol, orbital, probe_points, weights, atom_limit)
    reference_abs = float(np.max(np.abs(reference_values))) if reference_values.size else 0.0
    if reference_abs > 1.0e-12:
        values /= reference_abs
        values *= 0.08
    min_v = float(np.min(values)) if values.size else 0.0
    max_v = float(np.max(values)) if values.size else 0.0

    image = vtk.vtkImageData()
    image.SetDimensions(nx, ny, nz)
    image.SetOrigin(float(lower[0]), float(lower[1]), float(lower[2]))
    image.SetSpacing(float(axis_steps[0]), float(axis_steps[1]), float(axis_steps[2]))

    scalars = vtk.vtkFloatArray()
    scalars.SetName("fchk_orbital_preview")
    scalars.SetNumberOfComponents(1)
    scalars.SetNumberOfTuples(nx * ny * nz)
    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                point_id = ix + nx * (iy + ny * iz)
                scalars.SetValue(point_id, float(values[ix, iy, iz]))
    image.GetPointData().SetScalars(scalars)
    image.Modified()

    actual_factors = (1.0, 1.0, 1.0)
    if interp_enabled:
        coarse_dims = np.asarray([nx, ny, nz], dtype=np.float64)
        target_factor_by_spacing = max(1.0, float(spacing) / max(final_target_spacing, 1.0e-6))
        target_factor_by_points = max(1.0, float(final_max_points) / max(1.0, float(coarse_dims.max())))
        uniform_factor = max(1.0, min(target_factor_by_spacing, target_factor_by_points))
        actual_factors = (uniform_factor, uniform_factor, uniform_factor)
        if uniform_factor > 1.0001:
            image = _resample_image(image, actual_factors, interpolation_method)
            scalars_out = image.GetPointData().GetScalars()
            if scalars_out is not None:
                rng = scalars_out.GetRange()
                min_v, max_v = float(rng[0]), float(rng[1])

    rank = str(orbital.get("rank") or f"MO {orbital.get('index', '?')}")
    if interp_enabled and max(actual_factors) > 1.0001:
        method_text = str(interpolation_method or "linear")
        label = f"{rank} / 補完:{method_text} x{max(actual_factors):.2g}"
    else:
        label = rank
    return CubeData(path=f"fchk-preview://{Path(mol.path).name}/{rank}", image=image, scalar_range=(min_v, max_v), kind="molecular_orbital", label=label)

_ATOMIC_NUMBER_BY_SYMBOL = {symbol: i for i, symbol in enumerate(_ATOMIC_NUMBER_TO_SYMBOL) if symbol}


def _preview_grid_for_molecule(
    mol: Molecule,
    *,
    grid_spacing: float,
    padding: float,
    max_axis_points: int,
) -> Tuple[np.ndarray, float, Tuple[int, int, int], np.ndarray, np.ndarray, np.ndarray]:
    if mol is None or not mol.atoms:
        raise ValueError("分子がありません。")
    spacing = max(0.10, float(grid_spacing))
    pad = max(0.5, float(padding))
    max_points = max(24, min(160, int(max_axis_points)))
    coords = np.asarray([[a.x, a.y, a.z] for a in mol.atoms], dtype=np.float64)
    lower = coords.min(axis=0) - pad
    upper = coords.max(axis=0) + pad
    lengths = np.maximum(upper - lower, spacing)
    dims_arr = np.ceil(lengths / spacing).astype(int) + 1
    scale = max(float(dims_arr.max()) / float(max_points), 1.0)
    if scale > 1.0:
        spacing *= scale
        dims_arr = np.ceil(lengths / spacing).astype(int) + 1
    dims_arr = np.maximum(dims_arr, 3)
    nx, ny, nz = [int(x) for x in dims_arr]
    xs = lower[0] + np.arange(nx, dtype=np.float64) * spacing
    ys = lower[1] + np.arange(ny, dtype=np.float64) * spacing
    zs = lower[2] + np.arange(nz, dtype=np.float64) * spacing
    xg, yg, zg = np.meshgrid(xs, ys, zs, indexing="ij")
    return lower, float(spacing), (nx, ny, nz), xg, yg, zg


def _cube_from_numpy_values(
    values: np.ndarray,
    *,
    origin: Sequence[float],
    spacing: float,
    path: str,
    scalar_name: str,
    kind: str,
    label: str,
    render_options: Optional[Dict[str, Any]] = None,
) -> CubeData:
    nx, ny, nz = [int(v) for v in values.shape]
    min_v = float(np.min(values)) if values.size else 0.0
    max_v = float(np.max(values)) if values.size else 0.0
    image = vtk.vtkImageData()
    image.SetDimensions(nx, ny, nz)
    image.SetOrigin(float(origin[0]), float(origin[1]), float(origin[2]))
    image.SetSpacing(float(spacing), float(spacing), float(spacing))
    scalars = vtk.vtkFloatArray()
    scalars.SetName(scalar_name)
    scalars.SetNumberOfComponents(1)
    scalars.SetNumberOfTuples(nx * ny * nz)
    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                point_id = ix + nx * (iy + ny * iz)
                scalars.SetValue(point_id, float(values[ix, iy, iz]))
    image.GetPointData().SetScalars(scalars)
    image.Modified()
    return CubeData(
        path=path,
        image=image,
        scalar_range=(min_v, max_v),
        kind=kind,
        label=label,
        render_options=dict(render_options or {}),
    )


def make_molecule_density_preview_cube(
    mol: Molecule,
    density_kind: str = "electron_density",
    *,
    grid_spacing: float = 0.35,
    padding: float = 3.0,
    max_axis_points: int = 72,
    atom_limit: int = 350,
    interpolation_factor: int = 1,
    interpolation_enabled: Optional[bool] = None,
    interpolation_method: str = "linear",
    interpolation_grid_spacing: Optional[float] = None,
    interpolation_max_axis_points: Optional[int] = None,
) -> CubeData:
    """Create a lightweight preview cube for electron or spin density.

    This is intentionally a deterministic placeholder field.  It lets the UI,
    cube export path, and density visualization workflow operate before exact
    density-matrix/GTO evaluation is implemented.  FCHK/raw metadata remains on
    ``Molecule.metadata`` so this routine can be replaced later without changing
    callers.

    The interpolation arguments mirror ``make_fchk_orbital_preview_cube`` so the
    MO analysis window can apply the same coarse-grid/resampled-display workflow
    to molecular orbitals, electron density, and spin density.
    """
    kind = str(density_kind or "electron_density")
    if kind not in {"electron_density", "spin_density"}:
        raise ValueError(f"未対応の密度種別です: {density_kind}")

    spec = density_grid_spec_for_molecule(
        mol,
        GridSpec(spacing=grid_spacing, padding=padding, max_axis_points=max_axis_points),
    )

    # Stage 6: exact GTO density evaluation when FCHK density matrix or occupied
    # MO coefficients are available.  The deterministic atom-centered density
    # below remains the fallback for structures without sufficient FCHK data.
    try:
        result = evaluate_density_grid(mol, kind, spec)
        image = volume_grid_to_vtk_image(result.grid, scalar_name="fchk_density_exact")
        image, scalar_range, factors = _resample_exact_image_if_requested(
            image,
            interpolation_factor=interpolation_factor,
            interpolation_enabled=interpolation_enabled,
            interpolation_method=interpolation_method,
            interpolation_grid_spacing=interpolation_grid_spacing,
            interpolation_max_axis_points=interpolation_max_axis_points,
        )
        label = result.label
        if max(factors) > 1.0001:
            label = f"{label} / 補完:{interpolation_method or 'linear'} x{max(factors):.2g}"
        return CubeData(
            path=f"density-exact://{Path(mol.path or mol.name).name}/{kind}",
            image=image,
            scalar_range=scalar_range,
            kind=kind,
            label=label,
            grid=result.grid,
            render_options={
                "scalar_units": result.scalar_units or DENSITY_SCALAR_UNITS,
                "scalar_quantitative": bool(result.quantitative),
                "density_source": "exact_gto",
                "recommended_isovalue": float(DEFAULT_ISOVALUE_BY_DATA_KIND.get(kind, 0.001)),
            },
        )
    except Exception as exact_exc:
        fchk = mol.metadata.setdefault("fchk", {})
        fchk["last_exact_density_error"] = str(exact_exc)

    requested_spacing = max(0.10, float(spec.spacing))
    legacy_interp = max(1, min(4, int(round(float(interpolation_factor or 1)))))
    interp_enabled = bool(legacy_interp > 1 if interpolation_enabled is None else interpolation_enabled)

    if interp_enabled and interpolation_grid_spacing is None:
        spacing = requested_spacing * float(legacy_interp)
        final_target_spacing = requested_spacing
        final_max_points = max(24, min(240, int(max_axis_points)))
        coarse_max_points = max(12, int(math.ceil(final_max_points / float(legacy_interp))))
    else:
        spacing = requested_spacing
        final_target_spacing = max(0.05, float(interpolation_grid_spacing if interpolation_grid_spacing is not None else requested_spacing))
        final_max_points = max(24, min(240, int(interpolation_max_axis_points if interpolation_max_axis_points is not None else max_axis_points)))
        coarse_max_points = max(24, min(160, int(max_axis_points)))

    lower, spacing, dims, xg, yg, zg = _preview_grid_for_molecule(
        mol,
        grid_spacing=spacing,
        padding=padding,
        max_axis_points=coarse_max_points,
    )
    values = np.zeros(dims, dtype=np.float32)
    fchk = mol.metadata.get("fchk") or {}
    multiplicity = int(fchk.get("multiplicity") or mol.metadata.get("multiplicity") or 1)
    unpaired_hint = max(0, multiplicity - 1)
    atoms_iter = list(enumerate(mol.atoms[:max(1, int(atom_limit))]))
    for atom_i, atom in atoms_iter:
        z = max(1, int(_ATOMIC_NUMBER_BY_SYMBOL.get(atom.symbol, 1)))
        dx = xg - float(atom.x)
        dy = yg - float(atom.y)
        dz = zg - float(atom.z)
        r2 = dx * dx + dy * dy + dz * dz
        sigma = 0.32 + 0.040 * math.sqrt(min(float(z), 36.0))
        gaussian = np.exp(-r2 / (2.0 * sigma * sigma))
        if kind == "electron_density":
            # Positive atom-centered placeholder density.  The amplitude roughly
            # follows Z, but is normalized below for stable default isosurfaces.
            values += (float(z) * gaussian).astype(np.float32)
        else:
            # Prefer explicit per-atom spin populations if a future parser adds
            # them.  Otherwise distribute a deterministic signed pattern so the
            # spin-density visualization can be tested for open-shell systems.
            spin_pops = mol.metadata.get("spin_populations") or fchk.get("spin_populations") or []
            if atom_i < len(spin_pops):
                try:
                    weight = float(spin_pops[atom_i])
                except Exception:
                    weight = 0.0
            else:
                sign = 1.0 if ((atom_i + z) % 2 == 0) else -1.0
                magnitude = (0.25 + 0.75 * ((z % 8) + 1) / 8.0) * max(1, unpaired_hint or 1)
                weight = sign * magnitude
            values += (float(weight) * gaussian).astype(np.float32)

    max_abs = float(np.max(np.abs(values))) if values.size else 0.0
    if max_abs > 1.0e-12:
        if kind == "electron_density":
            values = (values / max_abs * 0.12).astype(np.float32)
        else:
            values = (values / max_abs * 0.08).astype(np.float32)
    base_label = "電子密度" if kind == "electron_density" else "スピン密度"
    label = f"{base_label} / 相対プレビュー（定量不可）"
    scalar_name = "electron_density_preview" if kind == "electron_density" else "spin_density_preview"
    fallback_render_options = {
        "scalar_units": "relative",
        "scalar_quantitative": False,
        "density_source": "fallback_atom_centered",
        "recommended_isovalue": float(DEFAULT_ISOVALUE_BY_DATA_KIND.get(kind, 0.001)),
    }
    cube = _cube_from_numpy_values(
        values,
        origin=lower,
        spacing=spacing,
        path=f"density-preview://{Path(mol.path or mol.name).name}/{kind}",
        scalar_name=scalar_name,
        kind=kind,
        label=label,
        render_options=fallback_render_options,
    )

    actual_factors = (1.0, 1.0, 1.0)
    if interp_enabled:
        coarse_dims = np.asarray(dims, dtype=np.float64)
        target_factor_by_spacing = max(1.0, float(spacing) / max(final_target_spacing, 1.0e-6))
        target_factor_by_points = max(1.0, float(final_max_points) / max(1.0, float(coarse_dims.max())))
        uniform_factor = max(1.0, min(target_factor_by_spacing, target_factor_by_points))
        actual_factors = (uniform_factor, uniform_factor, uniform_factor)
        if uniform_factor > 1.0001:
            image = _resample_image(cube.image, actual_factors, interpolation_method)
            scalars_out = image.GetPointData().GetScalars()
            if scalars_out is not None:
                rng = scalars_out.GetRange()
                scalar_range = (float(rng[0]), float(rng[1]))
            else:
                scalar_range = cube.scalar_range
            method_text = str(interpolation_method or "linear")
            cube = CubeData(
                path=cube.path,
                image=image,
                scalar_range=scalar_range,
                kind=kind,
                label=f"{label} / 補完:{method_text} x{max(actual_factors):.2g}",
                render_options=dict(cube.render_options),
            )
    return cube
