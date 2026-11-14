from __future__ import annotations

import numpy as np

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.orbital_display_defaults import DENSITY_QUALITY_PRESETS
from molecule_editor.core.orbital_grid import GridSpec, density_grid_spec_for_molecule, grid_template
from molecule_editor.core.fchk_visualization import make_molecule_density_preview_cube
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.rendering.volume import volume_grid_to_vtk_image
from vtkmodules.vtkFiltersCore import vtkFlyingEdges3D, vtkMassProperties


def _large_molecule() -> Molecule:
    centers = [(float(x), y, 0.0) for x in np.linspace(0.0, 45.0, 16) for y in (0.0, 3.0)]
    return Molecule(name="large_density", path="large_density.fchk", atoms=[Atom("C", *center) for center in centers])


def _synthetic_density_surface_metrics(quality: str) -> tuple[float, float]:
    mol = _large_molecule()
    preset = DENSITY_QUALITY_PRESETS[quality]
    template = grid_template(
        mol,
        density_grid_spec_for_molecule(
            mol,
            GridSpec(
                spacing=float(preset["grid_spacing"]),
                padding=float(preset["padding"]),
                max_axis_points=int(preset["max_axis_points"]),
            ),
        ),
    )
    nx, ny, nz = template.dimensions
    spacing = float(template.axes[0][0])
    origin = np.asarray(template.origin, dtype=np.float64)
    xs = origin[0] + np.arange(nx, dtype=np.float64) * spacing
    ys = origin[1] + np.arange(ny, dtype=np.float64) * spacing
    zs = origin[2] + np.arange(nz, dtype=np.float64) * spacing
    xg = xs[:, None, None]
    yg = ys[None, :, None]
    zg = zs[None, None, :]
    values = np.zeros((nx, ny, nz), dtype=np.float32)
    for atom in mol.atoms:
        values += np.exp(-1.2 * ((xg - atom.x) ** 2 + (yg - atom.y) ** 2 + (zg - atom.z) ** 2)).astype(np.float32)

    grid = VolumeGrid(template.dimensions, template.origin, template.axes, values.ravel(order="C"))
    image = volume_grid_to_vtk_image(grid, scalar_name="large_density_regression")
    contour = vtkFlyingEdges3D()
    contour.SetInputData(image)
    contour.SetValue(0, 0.05)
    contour.Update()
    surface = contour.GetOutput()
    assert surface.GetNumberOfPoints() > 0
    mass = vtkMassProperties()
    mass.SetInputData(surface)
    mass.Update()
    return float(mass.GetVolume()), spacing


def _relative_difference(a: float, b: float) -> float:
    return abs(a - b) / max(abs(a), abs(b), 1.0e-12)


def test_large_density_quality_uses_shared_axis_safety_cap() -> None:
    caps = {int(preset["max_axis_points"]) for preset in DENSITY_QUALITY_PRESETS.values()}
    assert caps == {160}


def test_large_density_high_medium_low_use_one_cap_constrained_grid() -> None:
    high_volume, high_spacing = _synthetic_density_surface_metrics("High")
    medium_volume, medium_spacing = _synthetic_density_surface_metrics("Medium")
    low_volume, low_spacing = _synthetic_density_surface_metrics("Low")

    # When the High-quality reference hits a safety cap, all density quality
    # choices must use that same effective sampling grid.  The physical
    # isosurface therefore remains stable instead of switching topology as the
    # requested quality changes.
    assert _relative_difference(medium_volume, high_volume) < 1.0e-6
    assert _relative_difference(low_volume, high_volume) < 1.0e-6
    assert medium_spacing == high_spacing
    assert low_spacing == high_spacing


def test_large_fallback_density_preview_uses_the_same_grid_at_all_qualities() -> None:
    mol = _large_molecule()
    images = []
    for quality in ("High", "Medium", "Low"):
        preset = DENSITY_QUALITY_PRESETS[quality]
        cube = make_molecule_density_preview_cube(
            mol,
            "electron_density",
            grid_spacing=float(preset["grid_spacing"]),
            padding=float(preset["padding"]),
            max_axis_points=int(preset["max_axis_points"]),
        )
        assert cube.image is not None
        images.append(cube.image)
    assert len({tuple(image.GetDimensions()) for image in images}) == 1
    assert len({tuple(float(v) for v in image.GetSpacing()) for image in images}) == 1


def test_density_and_mo_quality_presets_share_the_same_large_system_safety_cap() -> None:
    from molecule_editor.core.orbital_display_defaults import MO_QUALITY_PRESETS, quality_presets_for_data_kind

    assert quality_presets_for_data_kind("electron_density") is DENSITY_QUALITY_PRESETS
    assert quality_presets_for_data_kind("spin_density") is DENSITY_QUALITY_PRESETS
    assert quality_presets_for_data_kind("molecular_orbital") is MO_QUALITY_PRESETS
    assert {int(p["max_axis_points"]) for p in MO_QUALITY_PRESETS.values()} == {160}
    assert {int(p["max_axis_points"]) for p in DENSITY_QUALITY_PRESETS.values()} == {160}
