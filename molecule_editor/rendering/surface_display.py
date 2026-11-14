from __future__ import annotations

"""VTK actor builders for generic scalar surfaces used by surface-map tools."""

from typing import Iterable

import numpy as np

import molecule_editor.vtk_minimal as vtk
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.rendering.orbital_isosurface import make_orbital_isosurface_algorithm
from molecule_editor.rendering.styles import vtk_color
from molecule_editor.rendering.volume import volume_grid_to_vtk_image


def make_scalar_isosurface_actors(
    grid: VolumeGrid,
    isovalue: float,
    opacity: float,
    *,
    show_positive: bool = True,
    show_negative: bool = True,
) -> list[vtk.vtkActor]:
    iso = abs(float(isovalue))
    if iso <= 0.0:
        return []
    image = volume_grid_to_vtk_image(grid, scalar_name="surface")
    phases: list[tuple[float, tuple[float, float, float]]] = []
    if show_positive:
        phases.append((iso, (0.10, 0.25, 1.00)))
    if show_negative:
        phases.append((-iso, (1.00, 0.15, 0.10)))
    actors: list[vtk.vtkActor] = []
    for value, color in phases:
        surface = make_orbital_isosurface_algorithm(image, value)
        surface.Update()
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(surface.GetOutputPort())
        mapper.ScalarVisibilityOff()
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        vtk_color(prop, color)
        prop.SetOpacity(float(np.clip(opacity, 0.0, 1.0)))
        prop.SetSpecular(0.15)
        prop.SetSpecularPower(20)
        actors.append(actor)
    return actors
