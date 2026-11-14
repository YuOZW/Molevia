from __future__ import annotations

"""Deferred imports for the concrete Qt/VTK molecular viewport."""

from functools import lru_cache
from typing import Any


@lru_cache(maxsize=1)
def load_vtk_view_classes() -> tuple[Any, Any, Any, Any, Any]:
    from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
    from vtkmodules.vtkInteractionWidgets import vtkOrientationMarkerWidget
    from vtkmodules.vtkRenderingAnnotation import vtkAxesActor
    from vtkmodules.vtkRenderingCore import vtkRenderer

    from molecule_editor.gui.interactor_style import RightDragRotateStyle

    return (
        QVTKRenderWindowInteractor,
        vtkOrientationMarkerWidget,
        vtkAxesActor,
        vtkRenderer,
        RightDragRotateStyle,
    )
