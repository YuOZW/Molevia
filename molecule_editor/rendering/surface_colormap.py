from __future__ import annotations

"""Model-level helpers for coloring one scalar surface by another scalar grid."""

from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np

from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.core.volume_analysis import assert_compatible_grids, resample_to_grid

RGBA = Tuple[float, float, float, float]


@dataclass(frozen=True)
class SurfaceColorRange:
    vmin: float
    vmax: float
    center: float = 0.0

    def __post_init__(self) -> None:
        if float(self.vmin) >= float(self.vmax):
            raise ValueError("vmin must be smaller than vmax")

    @classmethod
    def symmetric_from_grid(cls, grid: VolumeGrid, percentile: Optional[float] = None) -> "SurfaceColorRange":
        values = np.asarray(grid.values, dtype=float)
        if values.size == 0:
            return cls(-1.0, 1.0)
        if percentile is not None:
            p = float(np.clip(percentile, 0.1, 100.0))
            max_abs = float(np.percentile(np.abs(values), p))
        else:
            max_abs = float(np.max(np.abs(values)))
        if max_abs <= 1.0e-15:
            max_abs = 1.0
        return cls(-max_abs, max_abs, 0.0)


@dataclass(frozen=True)
class SurfaceColorMapSettings:
    range: SurfaceColorRange
    positive_color: RGBA = (0.9, 0.1, 0.1, 1.0)
    negative_color: RGBA = (0.1, 0.2, 0.9, 1.0)
    neutral_color: RGBA = (0.9, 0.9, 0.9, 1.0)
    opacity: float = 1.0
    clamp: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "opacity", float(np.clip(self.opacity, 0.0, 1.0)))


def _mix(a: RGBA, b: RGBA, t: float, opacity: float) -> RGBA:
    t = float(np.clip(t, 0.0, 1.0))
    out = tuple(float(a[i]) * (1.0 - t) + float(b[i]) * t for i in range(4))
    return (out[0], out[1], out[2], float(out[3]) * opacity)


def map_scalar_to_rgba(value: float, settings: SurfaceColorMapSettings) -> RGBA:
    value = float(value)
    rng = settings.range
    if settings.clamp:
        value = float(np.clip(value, rng.vmin, rng.vmax))
    if value >= rng.center:
        denom = max(rng.vmax - rng.center, 1.0e-15)
        return _mix(settings.neutral_color, settings.positive_color, (value - rng.center) / denom, settings.opacity)
    denom = max(rng.center - rng.vmin, 1.0e-15)
    return _mix(settings.neutral_color, settings.negative_color, (rng.center - value) / denom, settings.opacity)


def scalar_values_to_rgba(values: np.ndarray, settings: SurfaceColorMapSettings) -> np.ndarray:
    flat = np.asarray(values, dtype=float).reshape(-1)
    out = np.empty((flat.size, 4), dtype=np.float32)
    for i, v in enumerate(flat):
        out[i, :] = map_scalar_to_rgba(float(v), settings)
    return out


@dataclass(frozen=True)
class SurfaceColorMapPlan:
    surface_grid: VolumeGrid
    color_grid: VolumeGrid
    settings: SurfaceColorMapSettings
    resampled: bool = False

    @classmethod
    def build(
        cls,
        surface_grid: VolumeGrid,
        color_grid: VolumeGrid,
        settings: Optional[SurfaceColorMapSettings] = None,
        *,
        resample: bool = False,
    ) -> "SurfaceColorMapPlan":
        if resample:
            color_grid = resample_to_grid(color_grid, surface_grid)
            resampled = True
        else:
            assert_compatible_grids(surface_grid, color_grid)
            resampled = False
        settings = settings or SurfaceColorMapSettings(SurfaceColorRange.symmetric_from_grid(color_grid, percentile=99.0))
        return cls(surface_grid=surface_grid, color_grid=color_grid, settings=settings, resampled=resampled)

    def color_for_flat_index(self, index: int) -> RGBA:
        return map_scalar_to_rgba(float(self.color_grid.values[int(index)]), self.settings)


def sample_axis_aligned_grid(grid: VolumeGrid, point: Tuple[float, float, float], *, clamp: bool = True) -> float:
    """Trilinearly sample a VolumeGrid at a Cartesian point.

    The historical function name is retained for API compatibility, but the
    implementation now uses the full three-axis basis so rotated/oblique Cube
    grids are sampled correctly as long as their axis matrix is invertible.
    """

    from molecule_editor.core.volume_analysis import values_as_3d

    axes = np.asarray(grid.axes, dtype=float)
    basis = axes.T
    try:
        frac_vec = np.linalg.solve(basis, np.asarray(point, dtype=float) - np.asarray(grid.origin, dtype=float))
    except np.linalg.LinAlgError as exc:
        raise ValueError("grid axis matrix is singular") from exc
    frac = []
    for i, raw in enumerate(frac_vec):
        v = float(raw)
        if clamp:
            v = float(np.clip(v, 0.0, grid.dimensions[i] - 1.0))
        elif v < 0.0 or v > grid.dimensions[i] - 1.0:
            raise ValueError("point outside grid")
        frac.append(v)
    arr = values_as_3d(grid)
    x, y, z = frac
    x0, y0, z0 = int(np.floor(x)), int(np.floor(y)), int(np.floor(z))
    x1, y1, z1 = min(x0 + 1, grid.dimensions[0] - 1), min(y0 + 1, grid.dimensions[1] - 1), min(z0 + 1, grid.dimensions[2] - 1)
    xd, yd, zd = x - x0, y - y0, z - z0
    c000 = arr[x0, y0, z0]
    c100 = arr[x1, y0, z0]
    c010 = arr[x0, y1, z0]
    c110 = arr[x1, y1, z0]
    c001 = arr[x0, y0, z1]
    c101 = arr[x1, y0, z1]
    c011 = arr[x0, y1, z1]
    c111 = arr[x1, y1, z1]
    c00 = c000 * (1.0 - xd) + c100 * xd
    c10 = c010 * (1.0 - xd) + c110 * xd
    c01 = c001 * (1.0 - xd) + c101 * xd
    c11 = c011 * (1.0 - xd) + c111 * xd
    c0 = c00 * (1.0 - yd) + c10 * yd
    c1 = c01 * (1.0 - yd) + c11 * yd
    return float(c0 * (1.0 - zd) + c1 * zd)


@dataclass(frozen=True)
class SurfaceVertexColorRecord:
    point: Tuple[float, float, float]
    scalar: float
    rgba: RGBA


@dataclass(frozen=True)
class SurfaceVertexColorPlan:
    records: Tuple[SurfaceVertexColorRecord, ...]
    settings: SurfaceColorMapSettings
    source_kind: str = "scalar"

    @property
    def scalar_range(self) -> Tuple[float, float]:
        if not self.records:
            return (0.0, 0.0)
        vals = [r.scalar for r in self.records]
        return (float(min(vals)), float(max(vals)))


def build_vertex_color_plan(
    points: np.ndarray,
    color_grid: VolumeGrid,
    settings: Optional[SurfaceColorMapSettings] = None,
    *,
    source_kind: str = "scalar",
) -> SurfaceVertexColorPlan:
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    settings = settings or SurfaceColorMapSettings(SurfaceColorRange.symmetric_from_grid(color_grid, percentile=99.0))
    records = []
    for p in pts:
        scalar = sample_axis_aligned_grid(color_grid, (float(p[0]), float(p[1]), float(p[2])))
        records.append(SurfaceVertexColorRecord((float(p[0]), float(p[1]), float(p[2])), scalar, map_scalar_to_rgba(scalar, settings)))
    return SurfaceVertexColorPlan(tuple(records), settings, source_kind=source_kind)


def apply_colormap_to_vtk_polydata(polydata, color_grid: VolumeGrid, settings: Optional[SurfaceColorMapSettings] = None):  # noqa: ANN001, ANN201
    """Attach RGBA point scalars to a vtkPolyData object.

    VTK is imported lazily so this module remains usable in lightweight test
environments.  The input polydata is modified and returned.
    """

    import molecule_editor.vtk_minimal as vtk
    from vtkmodules.util import numpy_support

    points_obj = polydata.GetPoints()
    if points_obj is None or points_obj.GetNumberOfPoints() == 0:
        return polydata
    pts = np.array([points_obj.GetPoint(i) for i in range(points_obj.GetNumberOfPoints())], dtype=float)
    plan = build_vertex_color_plan(pts, color_grid, settings=settings)
    rgba = np.asarray([r.rgba for r in plan.records], dtype=np.float32)
    colors = np.clip(np.rint(rgba * 255.0), 0, 255).astype(np.uint8)
    vtk_array = numpy_support.numpy_to_vtk(num_array=colors, deep=True, array_type=vtk.VTK_UNSIGNED_CHAR)
    vtk_array.SetNumberOfComponents(4)
    vtk_array.SetName("MoleviaSurfaceRGBA")
    polydata.GetPointData().SetScalars(vtk_array)
    return polydata


def make_colormapped_isosurface_actor(surface_grid: VolumeGrid, color_grid: VolumeGrid, iso: float, settings: Optional[SurfaceColorMapSettings] = None, *, resample: bool = False, opacity: float = 1.0):  # noqa: ANN201
    """Create a VTK actor for an isosurface colored by another scalar grid.

    This is the first real VTK bridge for Chemcraft-style ESP-on-density maps.
    It remains optional: importing this module does not require VTK until this
    function is called.
    """

    import molecule_editor.vtk_minimal as vtk
    from molecule_editor.rendering.volume import volume_grid_to_vtk_image

    plan = SurfaceColorMapPlan.build(surface_grid, color_grid, settings=settings, resample=resample)
    image = volume_grid_to_vtk_image(plan.surface_grid, scalar_name="surface")
    contour = vtk.vtkContourFilter()
    contour.SetInputData(image)
    contour.SetValue(0, float(iso))
    contour.ComputeNormalsOn()
    contour.Update()
    poly = contour.GetOutput()
    apply_colormap_to_vtk_polydata(poly, plan.color_grid, plan.settings)
    normals = vtk.vtkPolyDataNormals()
    normals.SetInputData(poly)
    normals.ConsistencyOn()
    normals.AutoOrientNormalsOn()
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(normals.GetOutputPort())
    mapper.ScalarVisibilityOn()
    mapper.SetColorModeToDirectScalars()
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetOpacity(float(np.clip(opacity, 0.0, 1.0)))
    actor.GetProperty().SetSpecular(0.15)
    actor.GetProperty().SetSpecularPower(20)
    return actor
