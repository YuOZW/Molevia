from __future__ import annotations

from typing import Any, List, Tuple

import molecule_editor.vtk_minimal as vtk

from molecule_editor.core.performance import perf_span
from molecule_editor.rendering.orbital_isosurface import make_orbital_isosurface_algorithm
from molecule_editor.rendering.styles import vtk_color


def make_cube_contour_actors(
    image: vtk.vtkImageData,
    iso: float,
    opacity: float,
    wireframe: bool,
    **_deprecated_options: Any,
) -> List[vtk.vtkActor]:
    """Create positive/negative contour actors with direct Flying Edges."""

    actors: List[vtk.vtkActor] = []
    if iso <= 0.0:
        return actors
    for value, color in ((iso, (0.10, 0.25, 1.00)), (-iso, (1.00, 0.15, 0.10))):
        surface = make_orbital_isosurface_algorithm(image, value)
        span_name = "mo.isosurface_positive" if value > 0.0 else "mo.isosurface_negative"
        with perf_span(span_name, isovalue=abs(float(value))):
            surface.Update()

        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(surface.GetOutputPort())
        mapper.ScalarVisibilityOff()

        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        vtk_color(prop, color)
        prop.SetOpacity(opacity)
        prop.SetSpecular(0.15)
        prop.SetSpecularPower(20)
        if wireframe:
            prop.SetRepresentationToWireframe()
            prop.SetLineWidth(1.5)
        actors.append(actor)
    return actors


def make_cube_contour_actors_for_cube(cube, iso: float, opacity: float, wireframe: bool) -> List[vtk.vtkActor]:
    return make_cube_contour_actors(cube.image, iso, opacity, wireframe)


def make_cube_point_cloud_actors(
    image: vtk.vtkImageData,
    iso: float,
    opacity: float,
    max_points_per_phase: int = 80000,
) -> List[vtk.vtkActor]:
    dims = image.GetDimensions()
    origin = image.GetOrigin()
    spacing = image.GetSpacing()
    scalars = image.GetPointData().GetScalars()
    if scalars is None or iso <= 0.0:
        return []
    nx, ny, nz = dims
    total = nx * ny * nz
    stride = max(1, int(round((total / (2 * max_points_per_phase)) ** (1.0 / 3.0))))

    pos_points = vtk.vtkPoints()
    neg_points = vtk.vtkPoints()
    for ix in range(0, nx, stride):
        for iy in range(0, ny, stride):
            for iz in range(0, nz, stride):
                point_id = ix + nx * (iy + ny * iz)
                val = scalars.GetTuple1(point_id)
                if abs(val) >= iso:
                    p = (origin[0] + ix * spacing[0], origin[1] + iy * spacing[1], origin[2] + iz * spacing[2])
                    if val >= 0:
                        pos_points.InsertNextPoint(p)
                    else:
                        neg_points.InsertNextPoint(p)

    def actor_from_points(points: vtk.vtkPoints, color: Tuple[float, float, float]) -> vtk.vtkActor:
        poly = vtk.vtkPolyData()
        poly.SetPoints(points)
        glyph = vtk.vtkVertexGlyphFilter()
        glyph.SetInputData(poly)
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(glyph.GetOutputPort())
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        vtk_color(prop, color)
        prop.SetOpacity(opacity)
        prop.SetPointSize(3.0)
        prop.LightingOff()
        return actor

    actors: List[vtk.vtkActor] = []
    if pos_points.GetNumberOfPoints() > 0:
        actors.append(actor_from_points(pos_points, (0.10, 0.25, 1.00)))
    if neg_points.GetNumberOfPoints() > 0:
        actors.append(actor_from_points(neg_points, (1.00, 0.15, 0.10)))
    return actors
