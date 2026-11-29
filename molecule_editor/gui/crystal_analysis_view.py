"""VTK presentation for saved crystallographic analyses."""

from collections import defaultdict

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkFiltersCore import vtkTubeFilter
from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper, vtkTextActor

from molecule_editor.crystal.analysis_layers import (
    analysis_layers, coordination_description, energy_display_settings, energy_scale_description, void_description,
)


def _geometry(points, cells, width):
    points_data = vtkPoints()
    points_data.SetData(numpy_to_vtk(np.asarray(points, dtype=np.float64).reshape(-1, 3), deep=True))
    connectivity = np.asarray(cells, dtype=np.int64).reshape(-1)
    cell_data = vtkCellArray()
    cell_data.SetData(numpy_to_vtkIdTypeArray(np.arange(0, len(connectivity) + 1, width, dtype=np.int64), deep=True),
                      numpy_to_vtkIdTypeArray(connectivity, deep=True))
    data = vtkPolyData()
    data.SetPoints(points_data)
    if width == 2:
        data.SetLines(cell_data)
    else:
        data.SetPolys(cell_data)
    return data


def _actor(color, opacity):
    mapper = vtkPolyDataMapper()
    mapper.ScalarVisibilityOff()
    actor = vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*color)
    actor.GetProperty().SetOpacity(opacity)
    actor.PickableOff()
    return actor


def cylinder_actor(rows, color, opacity):
    points = [point for start, end, _ in rows for point in (start, end)]
    data = _geometry(points, np.arange(len(points)), 2)
    radii = numpy_to_vtk(np.repeat([radius for _, _, radius in rows], 2), deep=True)
    radii.SetName("Cylinder radius (angstrom)")
    data.GetPointData().SetScalars(radii)
    tubes = vtkTubeFilter()
    tubes.SetInputData(data)
    tubes.SetVaryRadiusToVaryRadiusByAbsoluteScalar()
    tubes.SetNumberOfSides(16)
    tubes.CappingOn()
    actor = _actor(color, opacity)
    actor.GetMapper().SetInputConnection(tubes.GetOutputPort())
    return actor


def _energy_objects(layer, scales):
    from molecule_editor.crystal.energy_framework import energy_pair_display

    settings = energy_display_settings(layer, scales)
    groups = defaultdict(list)
    selected = settings.get("selected_pair")
    for pair in layer["pairs"]:
        if pair["id"] == selected and pair.get("duplicate_of"):
            selected = pair["duplicate_of"]
            break
    for pair in layer["pairs"]:
        visual = energy_pair_display(pair, layer, settings=settings)
        if visual["state"] != "visible":
            continue
        color = (0.95, 0.65, 0.10) if pair["id"] == selected else tuple(visual["color"])
        groups[color].append((pair["first"]["centroid"], pair["second"]["centroid"], visual["radius"]))
    actors = [cylinder_actor(rows, color, settings["opacity"]) for color, rows in groups.items()]
    legend = (energy_scale_description(layer, scales) + " · 青 E<0 / 赤 E>0 / 金 選択", (.17, .17, .17))
    return actors, legend


def _void_objects(layer):
    mesh = layer["mesh"]
    actors = []
    if mesh["triangles"]:
        surface = _actor((.09, .58, .60), layer["settings"]["opacity"])
        surface.GetMapper().SetInputData(_geometry(mesh["points"], mesh["triangles"], 3))
        actors.append(surface)
    return actors, (void_description(layer), (.08, .35, .36))


def _line_actor(segments, color, opacity):
    points = [point for segment in segments for point in segment]
    actor = _actor(color, opacity)
    actor.GetProperty().LightingOff()
    actor.GetProperty().SetLineWidth(2.0)
    actor.GetMapper().SetInputData(_geometry(points, np.arange(len(points)), 2))
    return actor


def _coordination_objects(layer):
    settings = layer["settings"]
    actors = []
    for center in layer["centers"]:
        mesh = center["mesh"]
        if mesh["triangles"]:
            surface = _actor((.58, .28, .80), settings["opacity"])
            surface.GetMapper().SetInputData(_geometry(mesh["points"], mesh["triangles"], 3))
            actors.append(surface)
        if center["edges"]:
            actors.append(_line_actor(center["edges"], (.42, .16, .58), .9))
    if settings["show_network"] and layer["network"]["display_edges"]:
        actors.append(_line_actor(layer["network"]["display_edges"], (.11, .48, .24), .92))
    return actors, (coordination_description(layer), (.25, .13, .38))


def clear_analysis_view(view):
    view._remove_actors(actor for group in getattr(view, "_crystal_analysis_actors", {}).values() for actor in group)
    view._remove_actors(getattr(view, "_crystal_analysis_legend_props", ()))
    view._crystal_analysis_actors = {}
    view._crystal_analysis_legend_props = []
    view._crystal_analysis_legends = []


def refresh_analysis_view(view):
    clear_analysis_view(view)
    scales = getattr(view, "_crystal_energy_scale_overrides", {})
    for layer in analysis_layers(view.molecule):
        if not layer["settings"]["visible"]:
            continue
        if layer["kind"] == "energy_framework":
            actors, legend = _energy_objects(layer, scales)
        elif layer["kind"] == "void_channel":
            actors, legend = _void_objects(layer)
        elif layer["kind"] == "coordination":
            actors, legend = _coordination_objects(layer)
        else:
            continue
        for actor in actors:
            view._add_actor(actor)
        view._crystal_analysis_actors[layer["id"]] = actors
        view._crystal_analysis_legends.append(legend)
    brightness = sum(view.renderer.GetBackground()) / 3
    ink = .15 if brightness > .5 else .95
    for index, (text, _) in enumerate(view._crystal_analysis_legends):
        label = vtkTextActor()
        label.SetInput(text)
        label.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
        label.SetPosition(.1, .97 - .035 * index)
        style = label.GetTextProperty()
        style.SetVerticalJustificationToTop()
        style.SetFontSize(14)
        style.SetColor(ink, ink, ink)
        label.PickableOff()
        view._add_actor2d(label)
        view._crystal_analysis_legend_props.append(label)
