from __future__ import annotations

from typing import Optional, Tuple

import numpy as np
import molecule_editor.vtk_minimal as vtk
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
from molecule_editor.rendering.vtk_cells import set_cell_array_from_legacy

from molecule_editor.config.constants import MAX_ATOMS
from molecule_editor.core.geometry_stats import get_molecule_geometry_stats
from molecule_editor.core.models import Molecule
from molecule_editor.rendering.styles import atom_color_u8, atom_radius, apply_atom_material_style, glyph_resolution_for_molecule


def _make_atom_polydata(mol: Molecule, display_mode: str, color_mode: str, style: str) -> tuple[vtk.vtkPolyData, np.ndarray]:
    stats = get_molecule_geometry_stats(mol)
    positions = np.ascontiguousarray(np.asarray(stats.positions, dtype=np.float32))
    n_atoms = int(positions.shape[0])
    if n_atoms > MAX_ATOMS:
        raise ValueError(f"Rendering is limited to {MAX_ATOMS:,} atoms")

    radii = np.asarray(stats.radii_for(f"atom_radius:{display_mode}", lambda symbol: atom_radius(symbol, display_mode)), dtype=np.float32)
    radius_scales = mol.metadata.get("figure_atom_radius_scales")
    if radius_scales is not None:
        multipliers = np.asarray(radius_scales, dtype=np.float32)
        if multipliers.shape != (n_atoms,) or not np.isfinite(multipliers).all() or np.any(multipliers <= 0.0):
            raise ValueError("Atom radius multipliers must be finite positive values for every displayed atom")
        radii = radii * multipliers
    scales = np.repeat(radii[:, None], 3, axis=1).astype(np.float32, copy=False)
    metadata_colors = mol.metadata.get("atom_colors_u8") if hasattr(mol, "metadata") else None
    if metadata_colors is not None:
        try:
            arr = np.asarray(metadata_colors, dtype=np.uint8)
            if arr.shape == (n_atoms, 3):
                colors = arr
            else:
                colors = np.asarray(
                    stats.array_for(
                        f"atom_color:{color_mode}:{style}",
                        lambda symbol: atom_color_u8(symbol, color_mode, style),
                        dtype=np.uint8,
                    ),
                    dtype=np.uint8,
                )
        except Exception:
            colors = np.asarray(
                stats.array_for(
                    f"atom_color:{color_mode}:{style}",
                    lambda symbol: atom_color_u8(symbol, color_mode, style),
                    dtype=np.uint8,
                ),
                dtype=np.uint8,
            )
    else:
        colors = np.asarray(
            stats.array_for(
                f"atom_color:{color_mode}:{style}",
                lambda symbol: atom_color_u8(symbol, color_mode, style),
                dtype=np.uint8,
            ),
            dtype=np.uint8,
        )

    points = vtk.vtkPoints()
    points.SetData(numpy_to_vtk(positions, deep=True))

    verts_np = np.empty((n_atoms, 2), dtype=np.int64)
    if n_atoms > 0:
        verts_np[:, 0] = 1
        verts_np[:, 1] = np.arange(n_atoms, dtype=np.int64)
    verts = vtk.vtkCellArray()
    if n_atoms > 0:
        set_cell_array_from_legacy(verts, n_atoms, numpy_to_vtkIdTypeArray(verts_np.ravel(), deep=True))

    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetVerts(verts)

    scale_array = numpy_to_vtk(np.ascontiguousarray(scales), deep=True)
    scale_array.SetName("scale")
    scale_array.SetNumberOfComponents(3)

    radius_array = numpy_to_vtk(np.ascontiguousarray(radii), deep=True)
    radius_array.SetName("radius")
    radius_array.SetNumberOfComponents(1)

    color_array = numpy_to_vtk(np.ascontiguousarray(colors), deep=True, array_type=vtk.VTK_UNSIGNED_CHAR)
    color_array.SetName("colors")
    color_array.SetNumberOfComponents(3)

    poly.GetPointData().AddArray(scale_array)
    poly.GetPointData().AddArray(radius_array)
    poly.GetPointData().SetScalars(color_array)
    return poly, radii


def _configure_direct_color_mapper(mapper: vtk.vtkMapper) -> None:
    if hasattr(mapper, "ScalarVisibilityOn"):
        mapper.ScalarVisibilityOn()
    if hasattr(mapper, "SetScalarModeToUsePointData"):
        mapper.SetScalarModeToUsePointData()
    if hasattr(mapper, "SetColorModeToDirectScalars"):
        mapper.SetColorModeToDirectScalars()


def make_atom_glyph_actor(
    mol: Molecule,
    display_mode: str,
    color_mode: str,
    style: str,
    high_quality: bool = True,
    *,
    outline: bool = False,
) -> Tuple[vtk.vtkActor, vtk.vtkPolyData, Optional[vtk.vtkSphereSource]]:
    """Build all atoms as one actor.

    In Line mode atoms are rendered as GL points, not small CPK spheres.
    Other modes use one GPU glyph mapper for all atom spheres. Only return a
    mutable source for meshes whose resolution can change on drag and export.
    """
    poly, _radii = _make_atom_polydata(mol, display_mode, color_mode, style)

    if display_mode == "Line":
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(poly)
        _configure_direct_color_mapper(mapper)

        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        prop.LightingOff()
        prop.SetPointSize(5.0)
        return actor, poly, None

    sphere_source = vtk.vtkSphereSource()
    sphere_source.SetRadius(1.0)
    theta_resolution, phi_resolution = glyph_resolution_for_molecule(mol, high_quality)
    sphere_source.SetThetaResolution(theta_resolution)
    sphere_source.SetPhiResolution(phi_resolution)

    mapper = vtk.vtkGlyph3DMapper()
    mapper.SetInputData(poly)
    mapper.SetSourceConnection(sphere_source.GetOutputPort())
    if hasattr(mapper, "OrientOff"):
        mapper.OrientOff()
    if hasattr(mapper, "ScalingOn"):
        mapper.ScalingOn()
    if hasattr(mapper, "SetScaleArray"):
        mapper.SetScaleArray("scale")
    if hasattr(mapper, "SetScaleModeToScaleByVectorComponents"):
        mapper.SetScaleModeToScaleByVectorComponents()
    elif hasattr(mapper, "SetScaleModeToScaleByComponents"):
        mapper.SetScaleModeToScaleByComponents()
    if hasattr(mapper, "SetScaleFactor"):
        mapper.SetScaleFactor(1.0)
    _configure_direct_color_mapper(mapper)

    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    apply_atom_material_style(prop, actor, style)

    if outline:
        from molecule_editor.rendering.outlines import apply_sphere_outline

        if apply_sphere_outline(actor, sphere_source, display_mode):
            return actor, poly, None
    return actor, poly, sphere_source




def make_atom_polydata_silhouette_actor(
    atom_polydata: vtk.vtkPolyData,
    sphere_source: Optional[vtk.vtkSphereSource],
    display_mode: str,
    camera: vtk.vtkCamera,
    line_width: float = 2.4,
) -> Optional[vtk.vtkActor]:
    """Create a separate sphere silhouette for the legacy rendering path.

    vtkPolyDataSilhouette requires polygonal input, so the atom glyphs are
    expanded through vtkGlyph3D before silhouette extraction.  The normal atom
    rendering path still uses vtkGlyph3DMapper for speed.
    """
    if sphere_source is None or display_mode == "Line":
        return None
    if not hasattr(vtk, "vtkPolyDataSilhouette"):
        return None

    glyph = vtk.vtkGlyph3D()
    glyph.SetInputData(atom_polydata)
    glyph.SetSourceConnection(sphere_source.GetOutputPort())
    if hasattr(glyph, "OrientOff"):
        glyph.OrientOff()
    if hasattr(glyph, "ScalingOn"):
        glyph.ScalingOn()
    if hasattr(glyph, "SetScaleModeToScaleByScalar"):
        glyph.SetScaleModeToScaleByScalar()
    if hasattr(glyph, "SetInputArrayToProcess") and hasattr(vtk, "vtkDataObject"):
        glyph.SetInputArrayToProcess(
            0,
            0,
            0,
            vtk.vtkDataObject.FIELD_ASSOCIATION_POINTS,
            "radius",
        )
    if hasattr(glyph, "SetScaleFactor"):
        glyph.SetScaleFactor(1.0)

    silhouette = vtk.vtkPolyDataSilhouette()
    silhouette.SetInputConnection(glyph.GetOutputPort())
    silhouette.SetCamera(camera)
    if hasattr(silhouette, "SetEnableFeatureAngle"):
        silhouette.SetEnableFeatureAngle(False)

    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(silhouette.GetOutputPort())

    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    prop.SetColor(0.0, 0.0, 0.0)
    prop.LightingOff()
    prop.SetLineWidth(float(line_width))
    if hasattr(actor, "PickableOff"):
        actor.PickableOff()
    return actor
