from __future__ import annotations

"""Conversion utilities between backend-neutral VolumeGrid and VTK."""

from typing import Sequence, Tuple

import numpy as np
import molecule_editor.vtk_minimal as vtk

from molecule_editor.core.volumetric import VolumeGrid


class VolumeRenderingError(ValueError):
    pass


def axis_aligned_spacing_from_grid(grid: VolumeGrid) -> Tuple[float, float, float]:
    spacing = []
    canonical = np.eye(3, dtype=np.float64)
    for i, axis in enumerate(grid.axes):
        vec = np.asarray(axis, dtype=np.float64)
        norm = float(np.linalg.norm(vec))
        if norm <= 1.0e-12:
            raise VolumeRenderingError("VolumeGrid axis vector has zero length")
        unit = vec / norm
        if float(np.linalg.norm(np.cross(unit, canonical[i]))) > 1.0e-5:
            raise VolumeRenderingError("Only axis-aligned VolumeGrid objects can be converted to vtkImageData")
        spacing.append(norm)
    return tuple(spacing)  # type: ignore[return-value]


def _numpy_to_vtk_float_array(values: np.ndarray, scalar_name: str) -> vtk.vtkFloatArray:
    array = np.ascontiguousarray(values, dtype=np.float32).reshape(-1)
    try:
        from vtkmodules.util.numpy_support import numpy_to_vtk
        from vtkmodules.vtkCommonCore import VTK_FLOAT

        scalars = numpy_to_vtk(num_array=array, deep=True, array_type=VTK_FLOAT)
        scalars.SetName(str(scalar_name or "scalar"))
        return scalars
    except Exception:
        # Keep a conservative fallback for minimal/headless VTK installations.
        scalars = vtk.vtkFloatArray()
        scalars.SetName(str(scalar_name or "scalar"))
        scalars.SetNumberOfComponents(1)
        scalars.SetNumberOfTuples(int(array.size))
        for i, value in enumerate(array):
            scalars.SetValue(int(i), float(value))
        return scalars


def volume_grid_to_vtk_image(grid: VolumeGrid, scalar_name: str = "scalar") -> vtk.vtkImageData:
    from molecule_editor.core.cube_fast import cube_values_to_vtk_point_order
    from molecule_editor.core.performance import perf_span

    nx, ny, nz = grid.dimensions
    with perf_span("rendering.volume.volume_grid_to_vtk_image", dimensions=tuple(int(v) for v in grid.dimensions), scalar_name=str(scalar_name or "scalar")):
        image = vtk.vtkImageData()
        image.SetDimensions(int(nx), int(ny), int(nz))
        image.SetOrigin(float(grid.origin[0]), float(grid.origin[1]), float(grid.origin[2]))
        image.SetSpacing(axis_aligned_spacing_from_grid(grid))
        vtk_values = cube_values_to_vtk_point_order(np.asarray(grid.values, dtype=np.float32), grid.dimensions)
        scalars = _numpy_to_vtk_float_array(vtk_values, str(scalar_name or "scalar"))
        image.GetPointData().SetScalars(scalars)
        image.Modified()
        return image


def vtk_image_to_volume_grid(image: vtk.vtkImageData, units: str = "angstrom") -> VolumeGrid:
    if image is None:
        raise VolumeRenderingError("vtkImageData is required")
    dims = tuple(int(v) for v in image.GetDimensions())
    origin = tuple(float(v) for v in image.GetOrigin())
    spacing = tuple(float(v) for v in image.GetSpacing())
    scalars = image.GetPointData().GetScalars()
    if scalars is None:
        raise VolumeRenderingError("vtkImageData has no scalar array")
    nx, ny, nz = dims
    values_3d = np.empty((nx, ny, nz), dtype=np.float32)
    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                point_id = ix + nx * (iy + ny * iz)
                try:
                    values_3d[ix, iy, iz] = float(scalars.GetTuple1(point_id))
                except AttributeError:
                    values_3d[ix, iy, iz] = float(scalars.GetValue(point_id))
    return VolumeGrid(
        dimensions=dims,
        origin=origin,
        axes=((spacing[0], 0.0, 0.0), (0.0, spacing[1], 0.0), (0.0, 0.0, spacing[2])),
        values=values_3d.ravel(order="C"),
        units=units,
    )
