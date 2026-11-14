from __future__ import annotations

"""Small VTK helper for direct MO isosurface extraction."""

from typing import Any

import molecule_editor.vtk_minimal as vtk


def make_orbital_isosurface_algorithm(
    image: vtk.vtkImageData,
    value: float,
    **_deprecated_options: Any,
) -> Any:
    """Build a direct ``vtkFlyingEdges3D`` pipeline.

    Extra keyword arguments are accepted for compatibility with pre-1.3.16
    callers, but no interpolation or mesh post-processing is performed.
    """

    contour = vtk.vtkFlyingEdges3D()
    contour.SetInputData(image)
    contour.SetValue(0, float(value))
    contour.ComputeNormalsOn()
    return contour
