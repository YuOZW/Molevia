from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.rendering.surface_colormap import (
    SurfaceColorMapPlan,
    SurfaceColorMapSettings,
    SurfaceColorRange,
    build_vertex_color_plan,
    make_colormapped_isosurface_actor,
    sample_axis_aligned_grid,
)


def _linear_grid(*, origin=(0.0, 0.0, 0.0), spacing=1.0, dims=(3, 3, 3)) -> VolumeGrid:
    xs = origin[0] + np.arange(dims[0], dtype=float) * spacing
    ys = origin[1] + np.arange(dims[1], dtype=float) * spacing
    zs = origin[2] + np.arange(dims[2], dtype=float) * spacing
    xg, yg, zg = np.meshgrid(xs, ys, zs, indexing="ij")
    values = xg + 2.0 * yg + 3.0 * zg
    return VolumeGrid(
        dims,
        origin,
        ((spacing, 0.0, 0.0), (0.0, spacing, 0.0), (0.0, 0.0, spacing)),
        values.astype(np.float32).reshape(-1),
    )


def test_trilinear_surface_sampling_uses_contour_vertex_position() -> None:
    grid = _linear_grid()
    point = (0.5, 1.25, 0.75)
    assert sample_axis_aligned_grid(grid, point) == pytest.approx(0.5 + 2.0 * 1.25 + 3.0 * 0.75)

    settings = SurfaceColorMapSettings(SurfaceColorRange(-12.0, 12.0))
    plan = build_vertex_color_plan(np.asarray([point, (2.0, 2.0, 2.0)]), grid, settings)
    assert plan.records[0].scalar == pytest.approx(5.25)
    assert plan.records[0].rgba != plan.records[1].rgba


def test_mapped_surface_requires_explicit_resample_for_incompatible_grids() -> None:
    surface = _linear_grid()
    color = _linear_grid(origin=(0.2, 0.0, 0.0))
    with pytest.raises(Exception):
        SurfaceColorMapPlan.build(surface, color, resample=False)

    plan = SurfaceColorMapPlan.build(surface, color, resample=True)
    assert plan.resampled is True
    assert plan.color_grid.dimensions == surface.dimensions
    assert plan.color_grid.origin == surface.origin
    assert plan.color_grid.axes == surface.axes


def test_vtk_colormapped_isosurface_has_direct_rgba_point_scalars() -> None:
    pytest.importorskip("vtkmodules")
    dims = (7, 7, 7)
    coords = np.linspace(-1.5, 1.5, dims[0])
    xg, yg, zg = np.meshgrid(coords, coords, coords, indexing="ij")
    density_values = np.exp(-(xg * xg + yg * yg + zg * zg))
    color_values = xg
    spacing = float(coords[1] - coords[0])
    axes = ((spacing, 0.0, 0.0), (0.0, spacing, 0.0), (0.0, 0.0, spacing))
    surface = VolumeGrid(dims, (-1.5, -1.5, -1.5), axes, density_values.astype(np.float32).reshape(-1))
    color = VolumeGrid(dims, (-1.5, -1.5, -1.5), axes, color_values.astype(np.float32).reshape(-1))
    settings = SurfaceColorMapSettings(SurfaceColorRange(-1.5, 1.5))

    actor = make_colormapped_isosurface_actor(surface, color, 0.25, settings, opacity=0.8)
    mapper = actor.GetMapper()
    mapper.Update()
    poly = mapper.GetInput()
    scalars = poly.GetPointData().GetScalars()
    assert scalars is not None
    assert scalars.GetName() == "MoleviaSurfaceRGBA"
    assert scalars.GetNumberOfComponents() == 4
    assert scalars.GetNumberOfTuples() == poly.GetNumberOfPoints()
    assert actor.GetProperty().GetOpacity() == pytest.approx(0.8)


def test_trilinear_sampling_supports_rotated_grid_axes() -> None:
    axes = ((0.0, 1.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    dims = (3, 3, 3)
    values = np.empty(dims, dtype=np.float32)
    for i in range(dims[0]):
        for j in range(dims[1]):
            for k in range(dims[2]):
                values[i, j, k] = i + 2.0 * j + 3.0 * k
    grid = VolumeGrid(dims, (0.0, 0.0, 0.0), axes, values.reshape(-1))
    # Fractional index (0.5, 1.25, 0.75) maps through the rotated basis.
    point = (-1.25, 0.5, 0.75)
    assert sample_axis_aligned_grid(grid, point) == pytest.approx(0.5 + 2.0 * 1.25 + 3.0 * 0.75)
