from __future__ import annotations

"""Narrow VTK import surface used by Molevia rendering code.

Importing ``vtkmodules.all`` pulls in many VTK IO, charting, web, testing, and
VR modules that are not needed for normal molecule editing.  This module exposes
only the VTK classes/constants used by the application code while importing the
rendering backends required for actor/mapper construction as side effects.
"""

from importlib import import_module

from vtkmodules.vtkCommonCore import VTK_UNSIGNED_CHAR, vtkDoubleArray, vtkFloatArray, vtkPoints
from vtkmodules.vtkCommonDataModel import (
    vtkCellArray,
    vtkDataObject,
    vtkImageData,
    vtkLine,
    vtkPolyData,
    vtkPolygon,
    vtkStructuredGrid,
    vtkTriangle,
)
from vtkmodules.vtkCommonMath import vtkMatrix4x4
from vtkmodules.vtkCommonTransforms import vtkTransform
from vtkmodules.vtkFiltersCore import vtkAppendPolyData, vtkContourFilter, vtkFlyingEdges3D, vtkGlyph3D, vtkPolyDataNormals, vtkTubeFilter
from vtkmodules.vtkFiltersGeneral import vtkTransformFilter, vtkVertexGlyphFilter
from vtkmodules.vtkFiltersSources import vtkArrowSource, vtkSphereSource
from vtkmodules.vtkImagingCore import vtkImageResample
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera
from vtkmodules.vtkInteractionWidgets import vtkOrientationMarkerWidget
from vtkmodules.vtkRenderingAnnotation import vtkAxesActor
from vtkmodules.vtkRenderingCore import (
    vtkActor,
    vtkActor2D,
    vtkCamera,
    vtkCoordinate,
    vtkGlyph3DMapper,
    vtkMapper,
    vtkPolyDataMapper,
    vtkPolyDataMapper2D,
    vtkProp,
    vtkProperty,
    vtkRenderer,
    vtkTextMapper,
)

# Rendering backend registrations.  Keep these as explicit side-effect imports
# rather than using vtkmodules.all.
from molecule_editor.vtk_backend import ensure_vtk_rendering_backend_registered

ensure_vtk_rendering_backend_registered()


# These wrappers also load extra DLLs. None is needed for a plain molecule.
_OPTIONAL_CLASSES = {
    "vtkPolyDataSilhouette": "vtkmodules.vtkFiltersHybrid",
    "vtkRenderLargeImage": "vtkmodules.vtkFiltersHybrid",
    "vtkImageGaussianSmooth": "vtkmodules.vtkImagingGeneral",
}


def __getattr__(name: str):
    module = _OPTIONAL_CLASSES.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    cls = getattr(import_module(module), name)
    globals()[name] = cls
    return cls


def __dir__() -> list[str]:
    return sorted(set(globals()) | _OPTIONAL_CLASSES.keys())
