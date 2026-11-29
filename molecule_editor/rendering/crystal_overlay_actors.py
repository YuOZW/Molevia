from __future__ import annotations

from math import atan2
from typing import Optional, Sequence

from molecule_editor.utils.lazy_numpy import np
from molecule_editor.utils.lazy_vtk import vtk


def _crystal_matrix(molecule: object) -> np.ndarray | None:
    metadata = getattr(molecule, "metadata", {}) or {}
    cell_md = metadata.get("crystal_unit_cell") or {}
    matrix = np.asarray(cell_md.get("frac_to_cart") or [], dtype=np.float64)
    if matrix.shape != (3, 3):
        return None
    return matrix


def _crystal_ranges(molecule: object) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]]:
    metadata = getattr(molecule, "metadata", {}) or {}
    ranges = metadata.get("crystal_cell_ranges") or ((0, 1), (0, 1), (0, 1))
    try:
        (a0, a1), (b0, b1), (c0, c1) = ranges
        return (int(a0), int(a1)), (int(b0), int(b1)), (int(c0), int(c1))
    except Exception:
        return (0, 1), (0, 1), (0, 1)


def set_actor_non_pickable(actor: object | None) -> None:
    if actor is not None and hasattr(actor, "PickableOff"):
        actor.PickableOff()


def build_crystal_cell_actor(molecule: object, *, visible: bool) -> Optional[object]:
    metadata = getattr(molecule, "metadata", {}) or {}
    if not metadata.get("crystal_view"):
        return None
    matrix = _crystal_matrix(molecule)
    if matrix is None:
        return None
    (a0, a1), (b0, b1), (c0, c1) = _crystal_ranges(molecule)

    points = vtk.vtkPoints()
    lines = vtk.vtkCellArray()

    def add_line(frac0: tuple[float, float, float], frac1: tuple[float, float, float]) -> None:
        p0 = np.asarray(frac0, dtype=np.float64) @ matrix
        p1 = np.asarray(frac1, dtype=np.float64) @ matrix
        i0 = points.InsertNextPoint(float(p0[0]), float(p0[1]), float(p0[2]))
        i1 = points.InsertNextPoint(float(p1[0]), float(p1[1]), float(p1[2]))
        line = vtk.vtkLine()
        line.GetPointIds().SetId(0, i0)
        line.GetPointIds().SetId(1, i1)
        lines.InsertNextCell(line)

    for ia in range(a0, a1 + 1):
        for ib in range(b0, b1 + 1):
            add_line((ia, ib, c0), (ia, ib, c1))
    for ia in range(a0, a1 + 1):
        for ic in range(c0, c1 + 1):
            add_line((ia, b0, ic), (ia, b1, ic))
    for ib in range(b0, b1 + 1):
        for ic in range(c0, c1 + 1):
            add_line((a0, ib, ic), (a1, ib, ic))

    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(lines)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    prop.SetColor(0.12, 0.12, 0.12)
    prop.SetLineWidth(1.3)
    prop.LightingOff()
    set_actor_non_pickable(actor)
    actor.SetVisibility(bool(visible))
    return actor


def make_line_actor(
    segments: Sequence[tuple[Sequence[float], Sequence[float]]],
    color: tuple[float, float, float],
    *,
    width: float = 2.0,
    dashed: bool = False,
    dash_fraction: float = 0.55,
) -> Optional[object]:
    points = vtk.vtkPoints()
    lines = vtk.vtkCellArray()

    def add_segment(p0: np.ndarray, p1: np.ndarray) -> None:
        i0 = points.InsertNextPoint(float(p0[0]), float(p0[1]), float(p0[2]))
        i1 = points.InsertNextPoint(float(p1[0]), float(p1[1]), float(p1[2]))
        line = vtk.vtkLine()
        line.GetPointIds().SetId(0, i0)
        line.GetPointIds().SetId(1, i1)
        lines.InsertNextCell(line)

    for raw0, raw1 in segments:
        p0 = np.asarray(raw0, dtype=np.float64)
        p1 = np.asarray(raw1, dtype=np.float64)
        length = float(np.linalg.norm(p1 - p0))
        if length < 1.0e-8:
            continue
        if dashed:
            nseg = max(2, int(length / 0.22))
            for i in range(nseg):
                a = i / nseg
                b = min((i + dash_fraction) / nseg, 1.0)
                add_segment(p0 * (1.0 - a) + p1 * a, p0 * (1.0 - b) + p1 * b)
        else:
            add_segment(p0, p1)
    if points.GetNumberOfPoints() == 0:
        return None
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(lines)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    prop.SetColor(float(color[0]), float(color[1]), float(color[2]))
    prop.SetLineWidth(float(width))
    prop.LightingOff()
    return actor


def _thermal_atom_transform(molecule: object, atom: object, record: object, probability: int) -> tuple[object, str]:
    from molecule_editor.crystal.adp import cif_u_to_cartesian, ellipsoid_transform, probability_scale, transform_cartesian_adp

    rec = record if isinstance(record, dict) else {}
    metadata = getattr(molecule, "metadata", {}) or {}
    uij, uiso = rec.get("uij"), rec.get("uiso")
    radius = max(0.12, min(0.45, float(getattr(atom, "radius", 0.25) or 0.25)))
    fallback = np.eye(3, dtype=np.float64) * radius
    if uij is not None:
        try:
            tensor = np.asarray(uij, dtype=np.float64)
            matrix = _crystal_matrix(molecule)
            basis = rec.get("uij_basis", metadata.get("adp_basis", "cif" if matrix is not None else "cartesian"))
            if basis == "cif":
                if matrix is None:
                    return fallback, "invalid"
                tensor = cif_u_to_cartesian(tensor, matrix)
                crystal = metadata.get("crystal_structure")
                operations = getattr(crystal, "symmetry_ops", [])
                index = int(rec.get("symop_index", 0))
                if operations and 0 <= index < len(operations):
                    rotation = operations[index].rotation
                elif rec.get("symop_text"):
                    from molecule_editor.crystal.symmetry import parse_symmetry_operation

                    rotation = parse_symmetry_operation(rec["symop_text"]).rotation
                else:
                    rotation = np.eye(3)
                tensor = transform_cartesian_adp(tensor, matrix, rotation)
            elif basis != "cartesian":
                return fallback, "invalid"
            return ellipsoid_transform(tensor, float(probability) / 100.0), "anisotropic"
        except (ValueError, TypeError, IndexError, np.linalg.LinAlgError):
            return fallback, "invalid"
    if uiso is not None:
        try:
            value = float(uiso)
            if np.isfinite(value) and value > 0.0:
                return np.eye(3) * (np.sqrt(value) * probability_scale(float(probability) / 100.0)), "isotropic"
        except (ValueError, TypeError):
            pass
        return fallback, "invalid"
    return fallback, "missing"


def _thermal_ellipsoid_glyph_mapper(molecule, atoms, instances, sphere, color_mode, style_mode, probability):
    """Store one center, scale and quaternion per ellipsoid for GPU instancing."""
    from molecule_editor.rendering.styles import atom_color_u8
    from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
    from vtkmodules.vtkCommonCore import vtkMath

    mapper = vtk.vtkGlyph3DMapper()
    required = ("SetOrientationModeToQuaternion", "SetScaleModeToScaleByVectorComponents", "SetOrientationArray")
    if any(not hasattr(mapper, name) for name in required):
        return None, ()
    count = len(atoms)
    centers = np.empty((count, 3), dtype=np.float64)
    scales = np.empty((count, 3), dtype=np.float64)
    quaternions = np.empty((count, 4), dtype=np.float64)
    colors = np.empty((count, 3), dtype=np.uint8)
    metadata = getattr(molecule, "metadata", {}) or {}
    metadata_colors = metadata.get("atom_colors_u8")
    if metadata_colors is None:
        metadata_colors = []
    statuses = []
    for index, atom in enumerate(atoms):
        record = instances[index] if index < len(instances) else {}
        transform, status = _thermal_atom_transform(molecule, atom, record, probability)
        statuses.append(status)
        centers[index] = atom.pos()
        scales[index] = np.linalg.norm(transform, axis=0)
        orientation = transform / scales[index]
        # VTK's quaternion convention is (w, x, y, z).
        quaternion = [0.0, 0.0, 0.0, 0.0]
        vtkMath.Matrix3x3ToQuaternion(orientation.tolist(), quaternion)
        quaternions[index] = quaternion
        try:
            color = metadata_colors[index] if index < len(metadata_colors) else atom_color_u8(atom.symbol, color_mode, style_mode)
        except (ValueError, TypeError, IndexError):
            color = atom_color_u8(atom.symbol, color_mode, style_mode)
        colors[index] = (230, 55, 160) if status == "invalid" else color
    points = vtk.vtkPoints()
    points.SetData(numpy_to_vtk(centers, deep=True))
    polydata = vtk.vtkPolyData()
    polydata.SetPoints(points)
    point_data = polydata.GetPointData()
    for name, values in (("adp_scale", scales), ("adp_orientation", quaternions), ("colors", colors)):
        array = numpy_to_vtk(values, deep=True)
        array.SetName(name)
        point_data.AddArray(array)
    point_data.SetActiveScalars("colors")
    source_indices = metadata.get("figure_source_indices")
    if source_indices is None:
        source_indices = range(count)
    selection_ids = numpy_to_vtkIdTypeArray(np.asarray(source_indices, dtype=np.int64), deep=True)
    selection_ids.SetName("source_atom_index")
    point_data.AddArray(selection_ids)
    mapper.SetInputData(polydata)
    mapper.SetSourceConnection(sphere.GetOutputPort())
    mapper.SetScaleArray("adp_scale")
    mapper.SetScaleModeToScaleByVectorComponents()
    mapper.SetScaleFactor(1.0)
    mapper.ScalingOn()
    mapper.SetOrientationArray("adp_orientation")
    mapper.SetOrientationModeToQuaternion()
    mapper.OrientOn()
    mapper.SetScalarModeToUsePointData()
    mapper.SetColorModeToDirectScalars()
    mapper.ScalarVisibilityOn()
    if hasattr(mapper, "SetSelectionIdArray"):
        mapper.SetSelectionIdArray("source_atom_index")
        mapper.UseSelectionIdsOn()
    return mapper, tuple(statuses)


def _thermal_ellipsoid_actor(mapper, statuses, style_mode):
    from molecule_editor.rendering.styles import apply_atom_material_style

    actor = vtk.vtkActor()
    actor.adp_display_status = tuple(statuses)
    actor.adp_glyph_batched = bool(mapper.IsA("vtkGlyph3DMapper"))
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    adp_style = str(style_mode or "solid").strip().lower()
    material_style = "Default" if adp_style in {"solid", "wireframe", "translucent", "ortep"} else style_mode
    apply_atom_material_style(prop, actor, material_style)
    if adp_style == "wireframe" and hasattr(prop, "SetRepresentationToWireframe"):
        prop.SetRepresentationToWireframe()
        prop.SetLineWidth(1.1)
    if adp_style == "translucent":
        prop.SetOpacity(0.38)
        actor.ForceTranslucentOn()
    else:
        prop.SetOpacity(1.0)
        actor.ForceOpaqueOn()
    return actor


def build_thermal_ellipsoid_actor(
    molecule: object,
    *,
    color_mode: str,
    style_mode: str,
    probability: int,
) -> Optional[object]:
    metadata = getattr(molecule, "metadata", {}) or {}
    if not metadata.get("crystal_view"):
        return None
    atoms = list(getattr(molecule, "atoms", []) or [])
    instances = metadata.get("crystal_instances") or []
    if not atoms or not instances:
        return None
    from molecule_editor.rendering.styles import atom_color_u8
    from vtkmodules.util.numpy_support import numpy_to_vtk

    sphere = vtk.vtkSphereSource()
    sphere.SetRadius(1.0)
    sphere.SetThetaResolution(18)
    sphere.SetPhiResolution(12)
    sphere.Update()
    adp_style = str(style_mode or "solid").strip().lower()
    if len(atoms) > 2500 and adp_style not in {"ortep", "wireframe"}:
        mapper, statuses = _thermal_ellipsoid_glyph_mapper(molecule, atoms, instances, sphere, color_mode, style_mode, probability)
        if mapper is not None:
            actor = _thermal_ellipsoid_actor(mapper, statuses, style_mode)
            actor.adp_source_metadata = metadata
            return actor
    append = vtk.vtkAppendPolyData()
    built = 0
    metadata_colors = metadata.get("atom_colors_u8")
    if metadata_colors is None:
        metadata_colors = []
    display_status = []
    for idx, atom in enumerate(atoms):
        rec = instances[idx] if idx < len(instances) else {}
        transform_matrix, status = _thermal_atom_transform(molecule, atom, rec, probability)
        display_status.append(status)
        transform = vtk.vtkTransform()
        mat = vtk.vtkMatrix4x4()
        mat.Identity()
        atom_pos = atom.pos()
        for r in range(3):
            for c in range(3):
                mat.SetElement(r, c, float(transform_matrix[r, c]))
            mat.SetElement(r, 3, float(atom_pos[r]))
        transform.SetMatrix(mat)
        filt = vtk.vtkTransformPolyDataFilter()
        filt.SetInputConnection(sphere.GetOutputPort())
        filt.SetTransform(transform)
        filt.Update()
        poly = vtk.vtkPolyData()
        poly.DeepCopy(filt.GetOutput())
        try:
            color = tuple(int(x) for x in metadata_colors[idx]) if idx < len(metadata_colors) else atom_color_u8(atom.symbol, color_mode, style_mode)
        except Exception:
            color = atom_color_u8(atom.symbol, color_mode, style_mode)
        if status == "invalid":
            color = (230, 55, 160)
        colors = np.tile(np.asarray(color, dtype=np.uint8), (poly.GetNumberOfPoints(), 1))
        arr = numpy_to_vtk(colors, deep=True, array_type=vtk.VTK_UNSIGNED_CHAR)
        arr.SetName("colors")
        arr.SetNumberOfComponents(3)
        poly.GetPointData().SetScalars(arr)
        append.AddInputData(poly)
        built += 1
    if built == 0:
        return None
    append.Update()
    normals = vtk.vtkPolyDataNormals()
    normals.SetInputConnection(append.GetOutputPort())
    if hasattr(normals, "SplittingOff"):
        normals.SplittingOff()
    if hasattr(normals, "ConsistencyOn"):
        normals.ConsistencyOn()
    if hasattr(normals, "AutoOrientNormalsOn"):
        normals.AutoOrientNormalsOn()
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(normals.GetOutputPort())
    if hasattr(mapper, "ScalarVisibilityOn"):
        mapper.ScalarVisibilityOn()
    if hasattr(mapper, "SetScalarModeToUsePointData"):
        mapper.SetScalarModeToUsePointData()
    if hasattr(mapper, "SetColorModeToDirectScalars"):
        mapper.SetColorModeToDirectScalars()
    return _thermal_ellipsoid_actor(mapper, display_status, style_mode)


def build_thermal_ellipsoid_cross_lines_actor(
    molecule: object,
    *,
    probability: int,
    line_width: float = 1.25,
) -> Optional[object]:
    """Create three crossed, principal-axis great circles on each ADP ellipsoid."""
    metadata = getattr(molecule, "metadata", {}) or {}
    if not metadata.get("crystal_view"):
        return None
    atoms = list(getattr(molecule, "atoms", []) or [])
    instances = metadata.get("crystal_instances") or []
    if not atoms or not instances:
        return None
    points = vtk.vtkPoints()
    lines = vtk.vtkCellArray()
    samples = 64
    built = 0
    for idx, atom in enumerate(atoms):
        # ORTEP cross-hatching is conventionally omitted for hydrogen atoms.
        # Leave the ellipsoid surface itself untouched; only skip its line actor.
        if str(getattr(atom, "symbol", "")).strip().upper() in {"H", "D", "T"}:
            continue
        rec = instances[idx] if idx < len(instances) else {}
        transform, status = _thermal_atom_transform(molecule, atom, rec, probability)
        if status not in {"anisotropic", "isotropic"}:
            continue
        center = np.asarray(atom.pos(), dtype=np.float64)
        for plane in ("xy", "xz", "yz"):
            lines.InsertNextCell(samples + 1)
            for step in range(samples + 1):
                theta = 2.0 * np.pi * step / samples
                if plane == "xy":
                    local = np.array([np.cos(theta), np.sin(theta), 0.0], dtype=np.float64)
                elif plane == "xz":
                    local = np.array([np.cos(theta), 0.0, np.sin(theta)], dtype=np.float64)
                else:
                    local = np.array([0.0, np.cos(theta), np.sin(theta)], dtype=np.float64)
                world = center + transform @ (local * 1.006)
                point_id = points.InsertNextPoint(float(world[0]), float(world[1]), float(world[2]))
                lines.InsertCellPoint(point_id)
        built += 1
    if built == 0:
        return None
    polydata = vtk.vtkPolyData()
    polydata.SetPoints(points)
    polydata.SetLines(lines)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(polydata)
    if hasattr(mapper, "ScalarVisibilityOff"):
        mapper.ScalarVisibilityOff()
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    prop.SetColor(0.025, 0.025, 0.025)
    prop.SetLineWidth(float(line_width))
    prop.LightingOff()
    if hasattr(actor, "PickableOff"):
        actor.PickableOff()
    if hasattr(actor, "ForceOpaqueOn"):
        actor.ForceOpaqueOn()
    return actor


def build_thermal_ellipsoid_outline_actor(
    ellipsoid_actor: object,
    camera: object,
    *,
    line_width: float = 2.4,
) -> Optional[object]:
    """Build a camera-facing silhouette from the rendered ellipsoid geometry."""
    if not hasattr(vtk, "vtkPolyDataSilhouette") or ellipsoid_actor is None or camera is None:
        return None
    mapper = ellipsoid_actor.GetMapper() if hasattr(ellipsoid_actor, "GetMapper") else None
    if mapper is None or not hasattr(mapper, "GetInputConnection"):
        return None
    if mapper.IsA("vtkGlyph3DMapper"):
        ellipsoid_actor.adp_outline_status = "GPU glyph ellipsoids use the large-scene display without silhouette outlines."
        metadata = getattr(ellipsoid_actor, "adp_source_metadata", None)
        if metadata is not None:
            metadata["crystal_ellipsoid_outline_status"] = ellipsoid_actor.adp_outline_status
        return None
    try:
        connection = mapper.GetInputConnection(0, 0)
    except Exception:
        connection = None
    if connection is None:
        return None
    silhouette = vtk.vtkPolyDataSilhouette()
    silhouette.SetInputConnection(connection)
    silhouette.SetCamera(camera)
    if hasattr(silhouette, "SetEnableFeatureAngle"):
        silhouette.SetEnableFeatureAngle(False)
    outline_mapper = vtk.vtkPolyDataMapper()
    outline_mapper.SetInputConnection(silhouette.GetOutputPort())
    outline_actor = vtk.vtkActor()
    outline_actor.SetMapper(outline_mapper)
    prop = outline_actor.GetProperty()
    prop.SetColor(0.0, 0.0, 0.0)
    prop.LightingOff()
    prop.SetLineWidth(float(line_width))
    if hasattr(outline_actor, "PickableOff"):
        outline_actor.PickableOff()
    return outline_actor


def build_miller_plane_actor(molecule: object, hkl: tuple[int, int, int] | None) -> Optional[object]:
    metadata = getattr(molecule, "metadata", {}) or {}
    if not metadata.get("crystal_view") or hkl is None:
        return None
    h, k, l = (int(hkl[0]), int(hkl[1]), int(hkl[2]))
    if h == k == l == 0:
        return None
    matrix = _crystal_matrix(molecule)
    if matrix is None:
        return None
    (a0, a1), (b0, b1), (c0, c1) = _crystal_ranges(molecule)
    vertices = [(x, y, z) for x in (a0, a1) for y in (b0, b1) for z in (c0, c1)]
    edges = [(0, 1), (0, 2), (0, 4), (3, 1), (3, 2), (3, 7), (5, 1), (5, 4), (5, 7), (6, 2), (6, 4), (6, 7)]
    normal = np.array([h, k, l], dtype=np.float64)
    pts: list[np.ndarray] = []
    for i, j in edges:
        p0 = np.asarray(vertices[i], dtype=np.float64)
        p1 = np.asarray(vertices[j], dtype=np.float64)
        f0 = float(np.dot(normal, p0) - 1.0)
        f1 = float(np.dot(normal, p1) - 1.0)
        if abs(f0) < 1e-8:
            pts.append(p0)
        if f0 * f1 < 0.0:
            t = f0 / (f0 - f1)
            pts.append(p0 + t * (p1 - p0))
        if abs(f1) < 1e-8:
            pts.append(p1)
    unique: list[np.ndarray] = []
    for p in pts:
        if not any(np.linalg.norm(p - q) < 1e-6 for q in unique):
            unique.append(p)
    if len(unique) < 3:
        return None
    cart_pts = [p @ matrix for p in unique]
    centroid = np.mean(np.asarray(cart_pts), axis=0)
    cart_normal = np.linalg.inv(matrix).T @ normal
    cart_normal /= max(float(np.linalg.norm(cart_normal)), 1e-12)
    ref = cart_pts[0] - centroid
    ref /= max(float(np.linalg.norm(ref)), 1e-12)
    ref2 = np.cross(cart_normal, ref)
    ordered = sorted(cart_pts, key=lambda p: atan2(float(np.dot(p - centroid, ref2)), float(np.dot(p - centroid, ref))))
    points = vtk.vtkPoints()
    polygon = vtk.vtkPolygon()
    polygon.GetPointIds().SetNumberOfIds(len(ordered))
    for idx, pnt in enumerate(ordered):
        pid = points.InsertNextPoint(float(pnt[0]), float(pnt[1]), float(pnt[2]))
        polygon.GetPointIds().SetId(idx, pid)
    cells = vtk.vtkCellArray()
    cells.InsertNextCell(polygon)
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetPolys(cells)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    prop.SetColor(0.90, 0.72, 0.12)
    prop.SetOpacity(0.30)
    prop.LightingOff()
    return actor
