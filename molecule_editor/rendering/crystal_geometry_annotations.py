"""VTK plane patches and reference vectors for defined crystal geometry."""

from __future__ import annotations

import numpy as np

from molecule_editor.utils.lazy_vtk import vtk


def geometry_annotation_segments(record: dict) -> list:
    points = record.get("points") or []
    if not points:
        return []
    segments = [(points[0], points[1])] if len(points) == 2 else []
    for plane in record.get("planes", ()):
        center = np.asarray(plane["centroid"])
        if plane.get("normal") is not None and record.get("kind") != "centroid":
            segments.append((center.tolist(), (center + np.asarray(plane["normal"]) * 1.5).tolist()))
        else:
            for axis in np.eye(3):
                segments.append(((center - axis * .12).tolist(), (center + axis * .12).tolist()))
    return segments


def geometry_plane_actor(plane: dict, points) -> object | None:
    from vtkmodules.vtkFiltersSources import vtkPlaneSource

    if plane.get("normal") is None:
        return None
    center = np.asarray(plane["centroid"])
    normal = np.asarray(plane["normal"])
    basis = np.eye(3)[int(np.argmin(np.abs(normal)))]
    first = np.cross(normal, basis)
    first /= np.linalg.norm(first)
    second = np.cross(normal, first)
    delta = np.asarray(points) - center
    half_u = max(float(np.max(np.abs(delta @ first))), .3) * 1.15
    half_v = max(float(np.max(np.abs(delta @ second))), .3) * 1.15
    source = vtkPlaneSource()
    source.SetOrigin(*(center - first * half_u - second * half_v))
    source.SetPoint1(*(center + first * half_u - second * half_v))
    source.SetPoint2(*(center - first * half_u + second * half_v))
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(source.GetOutputPort())
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(.32, .60, .78)
    actor.GetProperty().SetOpacity(.18)
    actor.GetProperty().LightingOff()
    actor.PickableOff()
    return actor
