from __future__ import annotations

import numpy as np

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.orbital_display_defaults import MO_QUALITY_PRESETS
from molecule_editor.core.orbital_grid import GridSpec, molecular_orbital_grid_template
from molecule_editor.core.fchk_visualization import make_fchk_orbital_preview_cube
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.rendering.volume import volume_grid_to_vtk_image
from vtkmodules.vtkFiltersCore import vtkFlyingEdges3D


def _large_molecule() -> Molecule:
    centers = [(float(x), y, 0.0) for x in np.linspace(0.0, 45.0, 16) for y in (0.0, 3.0)]
    return Molecule(name="large_mo", path="large_mo.fchk", atoms=[Atom("C", *center) for center in centers])


def _synthetic_orbital_surface_metrics(quality: str) -> tuple[tuple[float, ...], float, int]:
    mol = _large_molecule()
    preset = MO_QUALITY_PRESETS[quality]
    template = molecular_orbital_grid_template(
        mol,
        GridSpec(
            spacing=float(preset["grid_spacing"]),
            padding=float(preset["padding"]),
            max_axis_points=int(preset["max_axis_points"]),
        ),
    )
    nx, ny, nz = template.dimensions
    spacing = float(template.axes[0][0])
    origin = np.asarray(template.origin, dtype=np.float64)
    xs = origin[0] + np.arange(nx, dtype=np.float64) * float(template.axes[0][0])
    ys = origin[1] + np.arange(ny, dtype=np.float64) * float(template.axes[1][1])
    zs = origin[2] + np.arange(nz, dtype=np.float64) * float(template.axes[2][2])
    xg = xs[:, None, None]
    yg = ys[None, :, None]
    zg = zs[None, None, :]

    # Signed p-like lobes along a large molecule.  This catches quality-dependent
    # truncation/coarsening that can visibly alter MO nodal/lobe geometry.
    values = np.zeros((nx, ny, nz), dtype=np.float32)
    for i, atom in enumerate(mol.atoms):
        dx = xg - atom.x
        dy = yg - atom.y
        dz = zg - atom.z
        r2 = dx * dx + dy * dy + dz * dz
        sign = -1.0 if i % 2 else 1.0
        values += (sign * dy * np.exp(-0.9 * r2)).astype(np.float32)

    max_abs = float(np.max(np.abs(values)))
    assert max_abs > 0.0
    values = values / max_abs * 0.08
    grid = VolumeGrid(template.dimensions, template.origin, template.axes, values.ravel(order="C"))
    image = volume_grid_to_vtk_image(grid, scalar_name="large_mo_regression")
    contour = vtkFlyingEdges3D()
    contour.SetInputData(image)
    contour.SetValue(0, 0.020)
    contour.Update()
    surface = contour.GetOutput()
    assert surface.GetNumberOfPoints() > 0
    return tuple(float(v) for v in surface.GetBounds()), spacing, int(surface.GetNumberOfPoints())


def _bound_delta(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return max(abs(x - y) for x, y in zip(a, b))


def test_large_mo_quality_uses_shared_axis_safety_cap() -> None:
    assert {int(p["max_axis_points"]) for p in MO_QUALITY_PRESETS.values()} == {160}


def test_large_mo_quality_keeps_the_requested_domain_endpoints() -> None:
    mol = _large_molecule()
    expected_lower = np.array([-3.0, -3.0, -3.0])
    expected_upper = np.array([48.0, 6.0, 3.0])
    for quality in ("High", "Medium", "Low"):
        preset = MO_QUALITY_PRESETS[quality]
        grid = molecular_orbital_grid_template(
            mol,
            GridSpec(
                spacing=float(preset["grid_spacing"]),
                padding=float(preset["padding"]),
                max_axis_points=int(preset["max_axis_points"]),
            ),
        )
        lower = np.asarray(grid.origin, dtype=np.float64)
        upper = lower + (np.asarray(grid.dimensions, dtype=np.float64) - 1.0) * np.array(
            [grid.axes[0][0], grid.axes[1][1], grid.axes[2][2]], dtype=np.float64
        )
        assert np.allclose(lower, expected_lower)
        assert np.allclose(upper, expected_upper)


def test_large_fallback_mo_preview_keeps_the_requested_domain_endpoints() -> None:
    mol = _large_molecule()
    expected_lower = np.array([-3.0, -3.0, -3.0])
    expected_upper = np.array([48.0, 6.0, 3.0])
    orbital = {"index": 1, "rank": "HOMO"}
    for quality in ("High", "Medium", "Low"):
        preset = MO_QUALITY_PRESETS[quality]
        cube = make_fchk_orbital_preview_cube(
            mol,
            orbital,
            grid_spacing=float(preset["grid_spacing"]),
            padding=float(preset["padding"]),
            max_axis_points=int(preset["max_axis_points"]),
        )
        assert cube.image is not None
        lower = np.asarray(cube.image.GetOrigin(), dtype=np.float64)
        dims = np.asarray(cube.image.GetDimensions(), dtype=np.float64)
        steps = np.asarray(cube.image.GetSpacing(), dtype=np.float64)
        upper = lower + (dims - 1.0) * steps
        assert np.allclose(lower, expected_lower)
        assert np.allclose(upper, expected_upper)


def test_large_mo_high_medium_low_keep_same_lobe_envelope() -> None:
    high_bounds, high_spacing, high_points = _synthetic_orbital_surface_metrics("High")
    medium_bounds, medium_spacing, medium_points = _synthetic_orbital_surface_metrics("Medium")
    low_bounds, low_spacing, low_points = _synthetic_orbital_surface_metrics("Low")

    assert _bound_delta(high_bounds, medium_bounds) < 0.25
    assert _bound_delta(high_bounds, low_bounds) < 0.45
    assert abs(medium_spacing - high_spacing) < 0.05
    assert low_spacing <= 0.60
    assert high_points > 0 and medium_points > 0 and low_points > 0
