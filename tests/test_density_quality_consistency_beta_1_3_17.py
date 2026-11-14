from __future__ import annotations

import math

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.orbital_display_defaults import QUALITY_PRESETS, RECOMMENDED_ELECTRON_DENSITY_ISOVALUE
from molecule_editor.core.orbital_grid import GridSpec, evaluate_density_grid
from molecule_editor.rendering.volume import volume_grid_to_vtk_image
from vtkmodules.vtkFiltersCore import vtkFlyingEdges3D, vtkMassProperties


def _h2_fchk_like() -> Molecule:
    mol = Molecule(
        name="h2",
        path="h2.fchk",
        atoms=[Atom("H", -0.37, 0.0, 0.0), Atom("H", 0.37, 0.0, 0.0)],
        read_only=True,
    )
    c = 1.0 / math.sqrt(2.0)
    mol.metadata["fchk"] = {
        "n_basis": 2,
        "fields": {
            "Number of basis functions": 2,
            "Shell types": [0, 0],
            "Number of primitives per shell": [1, 1],
            "Shell to atom map": [1, 2],
            "Primitive exponents": [1.24, 1.24],
            "Contraction coefficients": [1.0, 1.0],
            "Alpha MO coefficients": [c, c, c, -c],
        },
        "orbitals": [
            {
                "index": 1,
                "rank": "HOMO",
                "occupation": 2.0,
                "coefficient_field": "Alpha MO coefficients",
                "coeff_offset": 0,
                "coeff_length": 2,
                "spin": "Restricted",
            }
        ],
    }
    return mol


def _surface_metrics(quality: str) -> tuple[float, tuple[float, float, float, float, float, float]]:
    preset = QUALITY_PRESETS[quality]
    result = evaluate_density_grid(
        _h2_fchk_like(),
        "electron_density",
        GridSpec(
            spacing=float(preset["grid_spacing"]),
            padding=float(preset["padding"]),
            max_axis_points=int(preset["max_axis_points"]),
        ),
    )
    image = volume_grid_to_vtk_image(result.grid, scalar_name="electron_density")
    contour = vtkFlyingEdges3D()
    contour.SetInputData(image)
    contour.SetValue(0, RECOMMENDED_ELECTRON_DENSITY_ISOVALUE)
    contour.Update()
    surface = contour.GetOutput()
    assert surface.GetNumberOfPoints() > 0

    mass = vtkMassProperties()
    mass.SetInputData(surface)
    mass.Update()
    return float(mass.GetVolume()), tuple(float(v) for v in surface.GetBounds())


def _relative_difference(a: float, b: float) -> float:
    return abs(a - b) / max(abs(a), abs(b), 1.0e-12)


def test_density_quality_presets_preserve_surface_shape_at_same_physical_isovalue() -> None:
    high_volume, high_bounds = _surface_metrics("High")
    medium_volume, medium_bounds = _surface_metrics("Medium")
    low_volume, low_bounds = _surface_metrics("Low")

    assert _relative_difference(medium_volume, high_volume) < 0.08
    assert _relative_difference(low_volume, high_volume) < 0.15

    # Resolution may move the interpolated contour, but its overall envelope
    # must stay recognizably the same instead of changing topology/scale.
    medium_bound_error = max(abs(a - b) for a, b in zip(medium_bounds, high_bounds))
    low_bound_error = max(abs(a - b) for a, b in zip(low_bounds, high_bounds))
    assert medium_bound_error < 0.20
    assert low_bound_error < 0.35
