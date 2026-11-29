"""VTK and publication rendering of aligned crystal field layers."""

import numpy as np
from PySide6 import QtCore, QtGui
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
from vtkmodules.vtkCommonCore import vtkLookupTable, vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkRenderingAnnotation import vtkScalarBarActor
from vtkmodules.vtkRenderingCore import vtkActor, vtkCellPicker, vtkPolyDataMapper

from molecule_editor.crystal.external_field_display import (
    crystal_fields, field_color, field_legend, field_rgb, verified_hirshfeld,
)


def _lookup_table(legend):
    bounds = legend.scale.range
    table = vtkLookupTable()
    table.SetRange(bounds.vmin, bounds.vmax)
    table.SetNumberOfTableValues(256)
    table.Build()
    table.SetNanColor(.48, .48, .48, 1.0)
    for index, value in enumerate(np.linspace(bounds.vmin, bounds.vmax, 256)):
        table.SetTableValue(index, *field_color(value, legend))
    return table


def _triangles(indices):
    triangles = np.asarray(indices, dtype=np.int64).reshape(-1)
    cells = vtkCellArray()
    cells.SetData(numpy_to_vtkIdTypeArray(np.arange(0, triangles.size + 1, 3, dtype=np.int64), deep=True),
                  numpy_to_vtkIdTypeArray(triangles, deep=True))
    return cells


def _field_actor(layer, legend):
    surface = layer["surface"]
    points = vtkPoints()
    points.SetData(numpy_to_vtk(np.asarray(surface["points"], dtype=np.float64).reshape(-1, 3), deep=True))
    data = vtkPolyData()
    data.SetPoints(points)
    data.SetPolys(_triangles(surface["triangles"]))
    mapper = vtkPolyDataMapper()
    mapper.SetInputData(data)
    display = layer["display"]
    analysis = verified_hirshfeld(layer)
    scalars = analysis["point_properties"]["d_norm"] if analysis is not None else surface.get("scalars")
    if scalars is None or not len(scalars):
        value = display.get("isovalue")
        if value is not None:
            scalars = np.full(points.GetNumberOfPoints(), value)
    if legend is not None and scalars is not None and len(scalars):
        data.GetPointData().SetScalars(numpy_to_vtk(np.asarray(scalars, dtype=np.float64), deep=True))
        mapper.SetLookupTable(_lookup_table(legend))
        mapper.UseLookupTableScalarRangeOn()
        mapper.InterpolateScalarsBeforeMappingOn()
    else:
        mapper.ScalarVisibilityOff()
    actor = vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*field_rgb(layer))
    actor.GetProperty().SetOpacity(display["opacity"])
    actor.GetProperty().LightingOff()
    actor.PickableOff()
    return actor


def clear_external_field_view(view):
    view._remove_actors(getattr(view, "_crystal_external_field_actors", {}).values())
    view._remove_actors(getattr(view, "_crystal_external_field_bars", ()))
    view._remove_actors(getattr(view, "_crystal_hirshfeld_highlights", {}).values())
    view._crystal_external_field_actors = {}
    view._crystal_external_field_bars = []
    view._crystal_external_field_legends = []
    view._crystal_hirshfeld_highlights = {}


def refresh_external_field_view(view):
    clear_external_field_view(view)
    ranges = getattr(view, "_crystal_external_field_scale_overrides", {})
    for layer in crystal_fields(view.molecule):
        display = layer["display"]
        if not display.get("visible", True) or not (layer.get("surface") or {}).get("triangles"):
            continue
        legend = field_legend(layer, ranges)
        actor = _field_actor(layer, legend)
        view._add_actor(actor)
        view._crystal_external_field_actors[layer["id"]] = actor
        if verified_hirshfeld(layer) is not None:
            update_hirshfeld_highlight(view, layer["id"], render=False)
        if legend is not None and display.get("colorbar"):
            view._crystal_external_field_legends.append(legend)
    split_legend = bool(getattr(view, "_crystal_external_field_global_legend", False))
    legends = list(dict.fromkeys(legend for legend in view._crystal_external_field_legends
                                if not split_legend or legend.shared_key is None))
    luminance = sum(channel * weight for channel, weight in zip(view.renderer.GetBackground(), (0.21, 0.72, 0.07)))
    text_value = 0.1 if luminance > 0.5 else 0.95
    for index, legend in enumerate(legends):
        bar = vtkScalarBarActor()
        bar.SetLookupTable(_lookup_table(legend))
        bar.SetTitle(legend.title)
        bar.SetOrientationToHorizontal()
        bar.SetNumberOfLabels(3)
        bar.SetLabelFormat("%.4g")
        bar.UnconstrainedFontSizeOn()
        bar.SetBarRatio(0.28)
        for text in (bar.GetTitleTextProperty(), bar.GetLabelTextProperty()):
            text.SetFontFamilyToArial()
            text.SetFontSize(13)
            text.SetColor(text_value, text_value, text_value)
            text.BoldOff()
            text.ItalicOff()
            text.ShadowOff()
        row = min(0.14, 0.84 / len(legends))
        bar.SetPosition(0.63, 0.035 + index * row)
        bar.SetWidth(0.34)
        bar.SetHeight(row)
        bar.PickableOff()
        view._add_actor2d(bar)
        view._crystal_external_field_bars.append(bar)
    view._crystal_hirshfeld_selection_changed = lambda layer_id, selection: update_hirshfeld_highlight(view, layer_id)


def update_hirshfeld_highlight(view, layer_id, *, render=True):
    old = view._crystal_hirshfeld_highlights.pop(layer_id, None)
    if old is not None:
        view._remove_actors((old,))
    layer = next((row for row in crystal_fields(view.molecule) if row["id"] == layer_id), {})
    analysis = verified_hirshfeld(layer)
    actor = view._crystal_external_field_actors.get(layer_id)
    selection = analysis["selection"]["triangles"] if analysis is not None else ()
    if actor is not None and selection:
        original = actor.GetMapper().GetInput()
        geometry = vtkPolyData()
        geometry.SetPoints(original.GetPoints())
        triangles = np.asarray(layer["surface"]["triangles"])
        geometry.SetPolys(_triangles(triangles[selection]))
        mapper = vtkPolyDataMapper()
        mapper.SetInputData(geometry)
        highlight = vtkActor()
        highlight.SetMapper(mapper)
        highlight.PickableOff()
        highlight.GetProperty().LightingOff()
        highlight.GetProperty().SetColor(1, .61, .04)
        highlight.GetProperty().SetRepresentationToWireframe()
        highlight.GetProperty().SetLineWidth(2.5)
        view._add_actor(highlight)
        view._crystal_hirshfeld_highlights[layer_id] = highlight
    if render:
        view._render()


def pick_hirshfeld_triangle(view, layer_id, x, y):
    actor = getattr(view, "_crystal_external_field_actors", {}).get(layer_id)
    if actor is None:
        return None
    picker = vtkCellPicker()
    picker.SetTolerance(0.0001)
    picker.PickFromListOn()
    picker.AddPickList(actor)
    actor.PickableOn()
    try:
        if picker.Pick(x, y, 0, view.renderer) and picker.GetCellId() >= 0:
            return picker.GetCellId()
    finally:
        actor.PickableOff()
    return None


def handle_hirshfeld_mouse_event(view, event):
    if (not isinstance(event, QtGui.QMouseEvent) or event.button() != QtCore.Qt.LeftButton
            or event.modifiers() != QtCore.Qt.NoModifier):
        return False
    kind = event.type()
    if kind == QtCore.QEvent.MouseButtonPress:
        position = event.position()
        x, y = view._qt_to_vtk_display(round(position.x()), round(position.y()))
        layer_id = view._crystal_hirshfeld_pick_layer_id
        triangle = pick_hirshfeld_triangle(view, layer_id, x, y)
        if triangle is not None:
            view._crystal_hirshfeld_pick_callback(layer_id, triangle)
    if kind in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonRelease, QtCore.QEvent.MouseButtonDblClick):
        event.accept()
        return True
    return False


def draw_field_legend(painter, legend, left, top, width, line):
    metrics = painter.fontMetrics()
    bounds = legend.scale.range
    painter.setPen(QtGui.QColor("black"))
    painter.drawText(left, round(top + metrics.ascent()),
                     metrics.elidedText(legend.title, QtCore.Qt.ElideRight, width))
    gradient = QtGui.QLinearGradient(left, 0, left + width, 0)
    stops = [(0.0, bounds.vmin), (1.0, bounds.vmax)]
    if bounds.vmin < bounds.center < bounds.vmax:
        stops.insert(1, ((bounds.center - bounds.vmin) / (bounds.vmax - bounds.vmin), bounds.center))
    for fraction, value in stops:
        gradient.setColorAt(fraction, QtGui.QColor.fromRgbF(*field_color(value, legend)))
    rect = QtCore.QRectF(left, top + line, width, line * 0.62)
    painter.fillRect(rect, QtGui.QBrush(gradient))
    painter.drawRect(rect)
    for text, x in ((f"{bounds.vmin:.4g}", left),
                    (f"{bounds.vmax:.4g}", left + width - metrics.horizontalAdvance(f"{bounds.vmax:.4g}"))):
        painter.drawText(x, round(top + line * 1.75 + metrics.ascent()), text)
