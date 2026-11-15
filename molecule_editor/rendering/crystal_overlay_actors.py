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
    max_ellipsoids = min(len(atoms), 2500)
    prob_scale = {10: 0.764, 30: 1.218, 50: 1.538, 70: 1.914, 90: 2.500, 95: 2.795, 99: 3.368}.get(
        int(probability), 1.538
    )
    from molecule_editor.rendering.styles import apply_atom_material_style, atom_color_u8
    from vtkmodules.util.numpy_support import numpy_to_vtk

    sphere = vtk.vtkSphereSource()
    sphere.SetRadius(1.0)
    sphere.SetThetaResolution(18)
    sphere.SetPhiResolution(12)
    sphere.Update()
    append = vtk.vtkAppendPolyData()
    built = 0
    metadata_colors = metadata.get("atom_colors_u8") or []
    for idx, atom in enumerate(atoms[:max_ellipsoids]):
        rec = instances[idx] if idx < len(instances) else {}
        uij = rec.get("uij") if isinstance(rec, dict) else None
        uiso = rec.get("uiso") if isinstance(rec, dict) else None
        try:
            if uij is not None:
                u = np.asarray(uij, dtype=np.float64)
                vals, vecs = np.linalg.eigh(u)
                vals = np.clip(vals, 0.0025, 0.35)
                axes = np.sqrt(vals) * prob_scale
                transform_matrix = vecs @ np.diag(axes)
            elif uiso is not None and float(uiso) > 0.0:
                axes = np.repeat(np.sqrt(float(uiso)) * prob_scale, 3)
                transform_matrix = np.diag(axes)
            else:
                radius = max(0.12, min(0.45, float(getattr(atom, "radius", 0.25) or 0.25)))
                transform_matrix = np.diag([radius, radius, radius])
        except Exception:
            continue
        if np.max(np.linalg.norm(transform_matrix, axis=0)) > 2.5:
            continue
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
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    adp_style = str(style_mode or "solid").strip().lower()
    material_style = "Default" if adp_style in {"solid", "wireframe", "translucent", "ortep"} else style_mode
    apply_atom_material_style(prop, actor, material_style)
    if adp_style == "wireframe" and hasattr(prop, "SetRepresentationToWireframe"):
        prop.SetRepresentationToWireframe()
        prop.SetLineWidth(1.1)
    elif adp_style == "translucent":
        prop.SetOpacity(0.38)
        if hasattr(actor, "ForceTranslucentOn"):
            actor.ForceTranslucentOn()
        return actor
    prop.SetOpacity(1.0)
    if hasattr(actor, "ForceOpaqueOn"):
        actor.ForceOpaqueOn()
    return actor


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
    prob_scale = {10: 0.764, 30: 1.218, 50: 1.538, 70: 1.914, 90: 2.500, 95: 2.795, 99: 3.368}.get(
        int(probability), 1.538
    )
    points = vtk.vtkPoints()
    lines = vtk.vtkCellArray()
    samples = 64
    built = 0
    for idx, atom in enumerate(atoms[:2500]):
        # ORTEP cross-hatching is conventionally omitted for hydrogen atoms.
        # Leave the ellipsoid surface itself untouched; only skip its line actor.
        if str(getattr(atom, "symbol", "")).strip().upper() in {"H", "D", "T"}:
            continue
        rec = instances[idx] if idx < len(instances) else {}
        uij = rec.get("uij") if isinstance(rec, dict) else None
        uiso = rec.get("uiso") if isinstance(rec, dict) else None
        try:
            if uij is not None:
                vals, vecs = np.linalg.eigh(np.asarray(uij, dtype=np.float64))
                transform = vecs @ np.diag(np.sqrt(np.clip(vals, 0.0025, 0.35)) * prob_scale)
            elif uiso is not None and float(uiso) > 0.0:
                transform = np.eye(3, dtype=np.float64) * (np.sqrt(float(uiso)) * prob_scale)
            else:
                radius = max(0.12, min(0.45, float(getattr(atom, "radius", 0.25) or 0.25)))
                transform = np.eye(3, dtype=np.float64) * radius
            if float(np.max(np.linalg.norm(transform, axis=0))) > 2.5:
                continue
            center = np.asarray(atom.pos(), dtype=np.float64)
        except Exception:
            continue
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
