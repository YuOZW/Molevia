from __future__ import annotations

from collections import deque
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np
import molecule_editor.vtk_minimal as vtk
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
from molecule_editor.rendering.vtk_cells import set_cell_array_from_legacy

from molecule_editor.config import elements as element_config
from molecule_editor.config.constants import MAX_TUBE_BONDS
from molecule_editor.core.geometry_stats import get_molecule_geometry_stats
from molecule_editor.core.models import AROMATIC_BOND_ORDER, Molecule, bond_display_line_count, normalize_bond_order
from molecule_editor.core.startup_trace import startup_mark, startup_span
from molecule_editor.rendering.styles import atom_color, reset_material_style_state, vtk_color
from molecule_editor.utils.geometry import as_vec3, perpendicular_offset, vec3_tuple


_FALLBACK_ATOMIC_NUMBERS: Dict[str, int] = {
    "H": 1, "He": 2,
    "Li": 3, "Be": 4, "B": 5, "C": 6, "N": 7, "O": 8, "F": 9, "Ne": 10,
    "Na": 11, "Mg": 12, "Al": 13, "Si": 14, "P": 15, "S": 16, "Cl": 17, "Ar": 18,
    "K": 19, "Ca": 20, "Sc": 21, "Ti": 22, "V": 23, "Cr": 24, "Mn": 25, "Fe": 26,
    "Co": 27, "Ni": 28, "Cu": 29, "Zn": 30, "Ga": 31, "Ge": 32, "As": 33, "Se": 34,
    "Br": 35, "Kr": 36, "Rb": 37, "Sr": 38, "Y": 39, "Zr": 40, "Nb": 41, "Mo": 42,
    "Tc": 43, "Ru": 44, "Rh": 45, "Pd": 46, "Ag": 47, "Cd": 48, "In": 49, "Sn": 50,
    "Sb": 51, "Te": 52, "I": 53, "Xe": 54, "Cs": 55, "Ba": 56, "La": 57, "Ce": 58,
    "Pr": 59, "Nd": 60, "Pm": 61, "Sm": 62, "Eu": 63, "Gd": 64, "Tb": 65, "Dy": 66,
    "Ho": 67, "Er": 68, "Tm": 69, "Yb": 70, "Lu": 71, "Hf": 72, "Ta": 73, "W": 74,
    "Re": 75, "Os": 76, "Ir": 77, "Pt": 78, "Au": 79, "Hg": 80, "Tl": 81, "Pb": 82,
    "Bi": 83, "Po": 84, "At": 85, "Rn": 86, "Fr": 87, "Ra": 88, "Ac": 89, "Th": 90,
    "Pa": 91, "U": 92, "Np": 93, "Pu": 94, "Am": 95, "Cm": 96, "Bk": 97, "Cf": 98,
    "Es": 99, "Fm": 100, "Md": 101, "No": 102, "Lr": 103, "Rf": 104, "Db": 105, "Sg": 106,
    "Bh": 107, "Hs": 108, "Mt": 109, "Ds": 110, "Rg": 111, "Cn": 112, "Nh": 113, "Fl": 114,
    "Mc": 115, "Lv": 116, "Ts": 117, "Og": 118,
}


def _atomic_number(symbol: str) -> int:
    """Return atomic number for display-direction heuristics."""
    try:
        raw = element_config.ELEMENT_CONFIG.element(symbol).get("atomic_number")
        if raw is not None:
            return int(raw)
    except Exception:
        pass
    return int(_FALLBACK_ATOMIC_NUMBERS.get(symbol, 0))


def _project_perpendicular(vec: np.ndarray, direction: np.ndarray) -> np.ndarray:
    return vec - direction * float(np.dot(vec, direction))


def _bond_adjacency(mol: Molecule) -> List[List[int]]:
    adjacency: List[List[int]] = [[] for _ in mol.atoms]
    for bond in mol.bonds:
        if 0 <= bond.i < len(mol.atoms) and 0 <= bond.j < len(mol.atoms):
            adjacency[bond.i].append(bond.j)
            adjacency[bond.j].append(bond.i)
    return adjacency


def _shortest_path_excluding_bond(
    adjacency: Sequence[Sequence[int]],
    start: int,
    goal: int,
    exclude_i: int,
    exclude_j: int,
) -> Optional[List[int]]:
    """Return a shortest alternative path, if start-goal bond belongs to a ring."""
    if start == goal:
        return [start]
    seen = {start}
    queue: deque[List[int]] = deque([[start]])
    while queue:
        path = queue.popleft()
        node = path[-1]
        for nxt in adjacency[node]:
            if (node == exclude_i and nxt == exclude_j) or (node == exclude_j and nxt == exclude_i):
                continue
            if nxt in seen:
                continue
            new_path = [*path, nxt]
            if nxt == goal:
                return new_path
            seen.add(nxt)
            queue.append(new_path)
    return None


def _oriented_aromatic_offset(
    mol: Molecule,
    bond_i: int,
    bond_j: int,
    adjacency: Sequence[Sequence[int]],
    offset_amount: float,
) -> np.ndarray:
    """Return the offset vector toward the dotted side of a 1.5-order bond.

    Ring bonds prefer the ring interior.  Non-ring delocalized bonds prefer the
    side where the highest-atomic-number directly attached substituent is found.
    The deterministic perpendicular fallback preserves the previous rendering
    when no chemically meaningful side can be inferred.
    """
    p1v = as_vec3(mol.atoms[bond_i].pos())
    p2v = as_vec3(mol.atoms[bond_j].pos())
    bond_vec = p2v - p1v
    bond_len = float(np.linalg.norm(bond_vec))
    if bond_len <= 1.0e-8:
        return perpendicular_offset(p1v, p2v, offset_amount)
    direction = bond_vec / bond_len
    midpoint = 0.5 * (p1v + p2v)

    # Ring case: place the dotted companion line on the ring-interior side.
    ring_path = _shortest_path_excluding_bond(adjacency, bond_i, bond_j, bond_i, bond_j)
    if ring_path is not None and len(ring_path) >= 3:
        ring_points = np.asarray([as_vec3(mol.atoms[idx].pos()) for idx in ring_path], dtype=np.float64)
        ring_center = np.mean(ring_points, axis=0)
        hint = _project_perpendicular(ring_center - midpoint, direction)
        hint_norm = float(np.linalg.norm(hint))
        if hint_norm > 1.0e-8:
            return hint / hint_norm * offset_amount

    # Non-ring case: point toward the side bearing the highest-Z directly bonded
    # substituent around this delocalized bond.  This is useful for imide,
    # carboxylate, nitro-like, and other non-cyclic 1.5-bond depictions.
    candidates: List[Tuple[int, float, np.ndarray]] = []
    for center_idx, other_idx in ((bond_i, bond_j), (bond_j, bond_i)):
        for neighbor_idx in adjacency[center_idx]:
            if neighbor_idx == other_idx:
                continue
            neighbor_pos = as_vec3(mol.atoms[neighbor_idx].pos())
            hint = _project_perpendicular(neighbor_pos - midpoint, direction)
            hint_norm = float(np.linalg.norm(hint))
            if hint_norm <= 1.0e-8:
                continue
            z = _atomic_number(mol.atoms[neighbor_idx].symbol)
            candidates.append((z, hint_norm, hint / hint_norm))
    if candidates:
        _z, _hint_norm, hint_unit = max(candidates, key=lambda item: (item[0], item[1]))
        return hint_unit * offset_amount

    return perpendicular_offset(p1v, p2v, offset_amount)


def parallel_bond_endpoints(
    p1: Sequence[float],
    p2: Sequence[float],
    order: int,
    offset_amount: float,
) -> List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]]:
    """Return full-length visual lines for a bond.

    This helper is kept for simple full-line callers.  The actual renderer uses
    _bond_visual_segments() so that aromatic/1.5 bonds can include a dotted
    companion line.
    """
    order = normalize_bond_order(order)
    line_count = bond_display_line_count(order)
    p1v = as_vec3(p1)
    p2v = as_vec3(p2)
    if line_count == 1:
        return [(vec3_tuple(p1v), vec3_tuple(p2v))]
    off = perpendicular_offset(p1v, p2v, offset_amount)
    if line_count == 2:
        return [
            (vec3_tuple(p1v + off), vec3_tuple(p2v + off)),
            (vec3_tuple(p1v - off), vec3_tuple(p2v - off)),
        ]
    return [
        (vec3_tuple(p1v), vec3_tuple(p2v)),
        (vec3_tuple(p1v + off), vec3_tuple(p2v + off)),
        (vec3_tuple(p1v - off), vec3_tuple(p2v - off)),
    ]


def _dotted_line_segments(
    q1: np.ndarray,
    q2: np.ndarray,
    *,
    display_mode: str,
) -> List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]]:
    """Split one visual line into short dash/dot-like segments.

    vtkTubeFilter has no per-cell dash pattern, so dotted aromatic bonds are
    represented by multiple short cells.  In ball-and-stick mode the capped tube
    segments read as dotted/dashed cylinders; in line mode they read as a dotted
    line.
    """
    vec = q2 - q1
    length = float(np.linalg.norm(vec))
    if length <= 1.0e-8:
        return []
    direction = vec / length
    if display_mode == "Line":
        dash_len = 0.095
        gap_len = 0.075
    else:
        dash_len = 0.115
        gap_len = 0.095
    pitch = dash_len + gap_len
    count = max(3, int(np.floor((length + gap_len) / pitch)))
    used = count * dash_len + (count - 1) * gap_len
    start_offset = max(0.0, 0.5 * (length - used))

    segments: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
    for idx in range(count):
        s0 = start_offset + idx * pitch
        s1 = min(s0 + dash_len, length)
        if s1 <= s0:
            continue
        segments.append((vec3_tuple(q1 + direction * s0), vec3_tuple(q1 + direction * s1)))
    return segments


def _bond_visual_segments(
    p1: Sequence[float],
    p2: Sequence[float],
    order: int,
    offset_amount: float,
    display_mode: str,
    dotted_side_offset: Optional[np.ndarray] = None,
) -> List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]]:
    """Return the line/tube cells used to visualize a bond.

    Bond order 4 is the MOL/SDF aromatic code used internally for a 1.5-order
    bond.  It is drawn as one full solid line and one dotted companion line.
    """
    order = normalize_bond_order(order)
    p1v = as_vec3(p1)
    p2v = as_vec3(p2)

    if order == AROMATIC_BOND_ORDER:
        if dotted_side_offset is not None and float(np.linalg.norm(dotted_side_offset)) > 1.0e-8:
            off = as_vec3(dotted_side_offset)
        else:
            off = perpendicular_offset(p1v, p2v, offset_amount)
        # The offset vector points to the requested dotted side.  Put the solid
        # companion on the opposite side so the two-line aromatic bond remains
        # centered around the actual atom-atom axis.
        solid = (vec3_tuple(p1v - off), vec3_tuple(p2v - off))
        dotted = _dotted_line_segments(p1v + off, p2v + off, display_mode=display_mode)
        return [solid, *dotted]

    return parallel_bond_endpoints(p1, p2, order, offset_amount)


def _bond_input_arrays(mol: Molecule) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    stats = get_molecule_geometry_stats(mol)
    positions = np.ascontiguousarray(np.asarray(stats.positions, dtype=np.float64).reshape((-1, 3)))
    pairs = np.empty((len(mol.bonds), 2), dtype=np.int64)
    orders = np.empty((len(mol.bonds),), dtype=np.int64)
    for index, bond in enumerate(mol.bonds):
        pairs[index, 0] = int(bond.i)
        pairs[index, 1] = int(bond.j)
        orders[index] = int(normalize_bond_order(bond.order))
    return positions, pairs, orders


def _aromatic_offset_array(
    mol: Molecule,
    positions: np.ndarray,
    pairs: np.ndarray,
    orders: np.ndarray,
    *,
    offset_amount: float,
) -> np.ndarray:
    offsets = np.zeros((len(pairs), 3), dtype=np.float64)
    aromatic_indices = np.flatnonzero(orders == AROMATIC_BOND_ORDER)
    if not len(aromatic_indices):
        return offsets
    adjacency = _bond_adjacency(mol)
    atom_count = len(positions)
    for index in aromatic_indices:
        i = int(pairs[index, 0])
        j = int(pairs[index, 1])
        if i < 0 or j < 0 or i >= atom_count or j >= atom_count:
            continue
        offsets[index, :] = _oriented_aromatic_offset(mol, i, j, adjacency, offset_amount)
    return offsets


def _make_bond_geometry_arrays_python_from_inputs(
    positions: np.ndarray,
    pairs: np.ndarray,
    orders: np.ndarray,
    aromatic_offsets: np.ndarray | None = None,
    *,
    display_mode: str,
    explicit_orders: bool,
) -> tuple[np.ndarray, np.ndarray]:
    """Build renderer line arrays from normalized numeric inputs.

    This is the authoritative Python fallback for the native bond-geometry
    kernel.  Keeping the array-level implementation separate makes native/Python
    benchmarks compare the same work without including Molecule construction or
    aromatic-side analysis.
    """

    positions = np.ascontiguousarray(np.asarray(positions, dtype=np.float64).reshape((-1, 3)))
    pairs = np.ascontiguousarray(np.asarray(pairs, dtype=np.int64).reshape((-1, 2)))
    orders = np.ascontiguousarray(np.asarray(orders, dtype=np.int64).reshape((-1,)))
    if aromatic_offsets is None:
        aromatic_offsets = np.zeros((len(pairs), 3), dtype=np.float64)
    else:
        aromatic_offsets = np.ascontiguousarray(
            np.asarray(aromatic_offsets, dtype=np.float64).reshape((-1, 3))
        )
    if len(orders) != len(pairs) or len(aromatic_offsets) != len(pairs):
        raise ValueError("bond pairs, orders, and aromatic offsets must have matching lengths")

    atom_count = len(positions)
    valid = (
        (pairs[:, 0] >= 0)
        & (pairs[:, 1] >= 0)
        & (pairs[:, 0] < atom_count)
        & (pairs[:, 1] < atom_count)
    )
    pairs = pairs[valid]
    orders = orders[valid]
    aromatic_offsets = aromatic_offsets[valid]
    if not len(pairs):
        return np.empty((0, 3), dtype=np.float32), np.empty((0, 3), dtype=np.int64)

    if not explicit_orders:
        n_lines = int(len(pairs))
        points_np = np.ascontiguousarray(positions[pairs].reshape((-1, 3)), dtype=np.float32)
        cells_np = np.empty((n_lines, 3), dtype=np.int64)
        cells_np[:, 0] = 2
        cells_np[:, 1] = np.arange(0, 2 * n_lines, 2, dtype=np.int64)
        cells_np[:, 2] = cells_np[:, 1] + 1
        return points_np, cells_np

    visual_segments: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
    offset_amount = 0.045 if display_mode == "Line" else 0.12
    for pair, order_value, dotted_side_offset in zip(pairs, orders, aromatic_offsets):
        i, j = int(pair[0]), int(pair[1])
        order = normalize_bond_order(int(order_value))
        visual_segments.extend(
            _bond_visual_segments(
                positions[i],
                positions[j],
                order,
                offset_amount,
                display_mode,
                dotted_side_offset if order == AROMATIC_BOND_ORDER else None,
            )
        )
    n_lines = len(visual_segments)
    points_np = np.empty((2 * n_lines, 3), dtype=np.float32)
    cells_np = np.empty((n_lines, 3), dtype=np.int64)
    for line_idx, (q1, q2) in enumerate(visual_segments):
        p0 = 2 * line_idx
        points_np[p0, :] = q1
        points_np[p0 + 1, :] = q2
        cells_np[line_idx, :] = (2, p0, p0 + 1)
    return points_np, cells_np


def _make_bond_geometry_arrays_python(
    mol: Molecule,
    display_mode: str,
    bond_order_display_mode: str,
    *,
    positions: np.ndarray | None = None,
    pairs: np.ndarray | None = None,
    orders: np.ndarray | None = None,
    aromatic_offsets: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    if positions is None or pairs is None or orders is None:
        positions, pairs, orders = _bond_input_arrays(mol)
    if aromatic_offsets is None and bond_order_display_mode != "Single":
        offset_amount = 0.045 if display_mode == "Line" else 0.12
        aromatic_offsets = _aromatic_offset_array(
            mol, positions, pairs, orders, offset_amount=offset_amount
        )
    return _make_bond_geometry_arrays_python_from_inputs(
        positions,
        pairs,
        orders,
        aromatic_offsets,
        display_mode=display_mode,
        explicit_orders=bond_order_display_mode != "Single",
    )


def _make_bond_geometry_arrays(
    mol: Molecule,
    display_mode: str,
    bond_order_display_mode: str,
) -> tuple[np.ndarray, np.ndarray]:
    positions, pairs, orders = _bond_input_arrays(mol)
    explicit_orders = bond_order_display_mode != "Single"
    offsets: np.ndarray | None = None
    # Importing the optional extension is not worthwhile for tiny structures,
    # while the large-scene path benefits from moving endpoint/cell generation
    # and dotted aromatic segmentation out of Python.
    if len(pairs) >= 256 and explicit_orders:
        offset_amount = 0.045 if display_mode == "Line" else 0.12
        offsets = _aromatic_offset_array(mol, positions, pairs, orders, offset_amount=offset_amount)
        from molecule_editor.native import native_function_available
        from molecule_editor.native.bond_geometry import build_bond_geometry_native

        native_result = None
        if native_function_available("build_bond_geometry"):
            with startup_span(
                "bond_geometry.native",
                bond_count=len(pairs),
                explicit_orders=explicit_orders,
            ):
                native_result = build_bond_geometry_native(
                    positions,
                    pairs,
                    orders,
                    display_mode=display_mode,
                    explicit_orders=explicit_orders,
                    aromatic_offsets=offsets,
                )
        else:
            # Preserve the native call counter's fallback accounting without
            # reporting a misleading native-duration span.
            native_result = build_bond_geometry_native(
                positions,
                pairs,
                orders,
                display_mode=display_mode,
                explicit_orders=explicit_orders,
                aromatic_offsets=offsets,
            )
        if native_result is not None:
            points_np, cells_np = native_result
            startup_mark(
                "bond_geometry_segment_count",
                backend="native",
                bond_count=len(pairs),
                segment_count=int(cells_np.shape[0]),
                explicit_orders=explicit_orders,
            )
            return points_np, cells_np
    with startup_span(
        "bond_geometry.python_fallback",
        bond_count=len(pairs),
        explicit_orders=explicit_orders,
    ):
        points_np, cells_np = _make_bond_geometry_arrays_python(
            mol,
            display_mode,
            bond_order_display_mode,
            positions=positions,
            pairs=pairs,
            orders=orders,
            aromatic_offsets=offsets,
        )
    startup_mark(
        "bond_geometry_segment_count",
        backend="python_fallback",
        bond_count=len(pairs),
        segment_count=int(cells_np.shape[0]),
        explicit_orders=explicit_orders,
    )
    return points_np, cells_np


def _polydata_from_bond_arrays(points_np: np.ndarray, cells_np: np.ndarray) -> tuple[Optional[vtk.vtkPolyData], int]:
    n_lines = int(cells_np.shape[0])
    if n_lines <= 0:
        return None, 0
    points = vtk.vtkPoints()
    points.SetData(numpy_to_vtk(np.ascontiguousarray(points_np, dtype=np.float32), deep=True))
    cells = vtk.vtkCellArray()
    set_cell_array_from_legacy(
        cells,
        n_lines,
        numpy_to_vtkIdTypeArray(np.ascontiguousarray(cells_np, dtype=np.int64).ravel(), deep=True),
    )
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(cells)
    return poly, n_lines


def _make_bond_polydata(
    mol: Molecule,
    display_mode: str,
    bond_order_display_mode: str = "Explicit",
) -> tuple[Optional[vtk.vtkPolyData], int]:
    if not mol.bonds or display_mode in {"CPK", "VDW"}:
        return None, 0
    points_np, cells_np = _make_bond_geometry_arrays(mol, display_mode, bond_order_display_mode)
    return _polydata_from_bond_arrays(points_np, cells_np)


def _make_bond_mapper(
    poly: vtk.vtkPolyData,
    display_mode: str,
    n_lines: int,
    style: str = "Default",
    tube_sides_override: Optional[int] = None,
) -> tuple[vtk.vtkMapper, bool]:
    use_tubes = display_mode == "Ball-and-stick" and n_lines <= MAX_TUBE_BONDS
    if use_tubes:
        tube = vtk.vtkTubeFilter()
        tube.SetInputData(poly)
        tube.SetRadius(0.070 if style == "Matte" else 0.055)
        # Glossy materials reveal polygon facets more easily, so use more
        # tube sides for smoother plastic/metal/glass bond highlights.
        if tube_sides_override is not None:
            tube.SetNumberOfSides(max(3, int(tube_sides_override)))
        elif style in {"Plastic", "Metallic", "Glass"}:
            tube.SetNumberOfSides(20)
        elif style == "Matte":
            tube.SetNumberOfSides(14)
        else:
            tube.SetNumberOfSides(10)
        tube.CappingOn()
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(tube.GetOutputPort())
        return mapper, True
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    return mapper, False



def make_bond_actor_from_polydata(
    poly: vtk.vtkPolyData,
    display_mode: str,
    n_lines: int,
    color_mode: str,
    style: str,
    *,
    bond_tube_sides_override: Optional[int] = None,
) -> tuple[vtk.vtkActor, bool]:
    """Build a styled actor while sharing existing source bond polydata."""
    mapper, use_tubes = _make_bond_mapper(
        poly,
        display_mode,
        int(n_lines),
        style=style,
        tube_sides_override=bond_tube_sides_override,
    )
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    _apply_bond_actor_style(actor, actor.GetProperty(), display_mode, color_mode, style, use_tubes)
    return actor, use_tubes


class BondActorBuildResult(NamedTuple):
    actor: vtk.vtkActor
    polydata: vtk.vtkPolyData
    n_lines: int
    use_tubes: bool



def make_batched_bond_actor_result(
    mol: Molecule,
    display_mode: str,
    color_mode: str,
    style: str,
    bond_order_display_mode: str = "Explicit",
    bond_tube_sides_override: Optional[int] = None,
) -> Optional[BondActorBuildResult]:
    """Build all bonds and keep the source polydata for geometry-only updates."""
    poly, n_lines = _make_bond_polydata(mol, display_mode, bond_order_display_mode)
    if poly is None:
        return None

    actor, use_tubes = make_bond_actor_from_polydata(
        poly,
        display_mode,
        n_lines,
        color_mode,
        style,
        bond_tube_sides_override=bond_tube_sides_override,
    )
    return BondActorBuildResult(actor=actor, polydata=poly, n_lines=n_lines, use_tubes=use_tubes)


def make_bond_polydata_for_geometry_update(
    mol: Molecule,
    display_mode: str,
    bond_order_display_mode: str = "Explicit",
) -> tuple[Optional[vtk.vtkPolyData], int]:
    """Return bond polydata using the same visual segmentation as the actor path."""
    return _make_bond_polydata(mol, display_mode, bond_order_display_mode)


def _apply_bond_actor_style(
    actor: vtk.vtkActor,
    prop: vtk.vtkProperty,
    display_mode: str,
    color_mode: str,
    style: str,
    use_tubes: bool,
) -> None:
    base = atom_color("C", color_mode, style)
    if color_mode == "Monochrome":
        bond_color = (0.48, 0.48, 0.48)
    elif style == "Metallic":
        bond_color = (0.62, 0.62, 0.66)
    elif style == "Glass":
        bond_color = (0.72, 0.82, 0.92)
    elif style == "Matte":
        bond_color = (0.02, 0.02, 0.02)
    else:
        # Neutral gray bond color, slightly adapted to the selected style.
        bond_color = tuple(max(0.32, min(0.70, 0.42 + 0.18 * c)) for c in base)
    vtk_color(prop, bond_color)

    # Bond actors are reused by dirty style refresh.  Restore the effective VTK
    # default material first so Glass opacity/translucency and the previous
    # style's ambient/diffuse/specular state cannot leak into the next style.
    reset_material_style_state(
        prop,
        actor,
        ambient=0.0,
        diffuse=1.0,
        specular=0.0,
        specular_power=1.0,
    )

    if use_tubes and style == "Metallic":
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetAmbient(0.12)
        prop.SetDiffuse(0.35)
        prop.SetSpecular(1.0)
        prop.SetSpecularPower(150.0)
        if hasattr(prop, "SetSpecularColor"):
            prop.SetSpecularColor(1.0, 1.0, 1.0)
    elif use_tubes and style == "Glass":
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetAmbient(0.20)
        prop.SetDiffuse(0.35)
        prop.SetSpecular(0.70)
        prop.SetSpecularPower(80.0)
        prop.SetOpacity(0.45)
        if hasattr(actor, "ForceTranslucentOn"):
            actor.ForceTranslucentOn()
    elif use_tubes and style == "Plastic":
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetAmbient(0.10)
        prop.SetDiffuse(0.64)
        prop.SetSpecular(0.70)
        prop.SetSpecularPower(105.0)
        if hasattr(prop, "SetSpecularColor"):
            prop.SetSpecularColor(1.0, 1.0, 1.0)
    elif use_tubes and style == "Pastel":
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetAmbient(0.28)
        prop.SetDiffuse(0.68)
        prop.SetSpecular(0.08)
        prop.SetSpecularPower(14.0)
    elif use_tubes and style == "Matte":
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetAmbient(0.32)
        prop.SetDiffuse(0.62)
        prop.SetSpecular(0.08)
        prop.SetSpecularPower(12.0)
    elif use_tubes and style != "Flat":
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetSpecular(0.12)
        prop.SetSpecularPower(20.0)
    else:
        prop.LightingOff()
        prop.SetLineWidth(3.2 if style == "Matte" else (2.0 if display_mode == "Line" else 3.0))
    # Polygon edges would expose every facet. The view applies the tube
    # outline shader (or a separate compatibility actor) after styling.



def make_batched_bond_actor(
    mol: Molecule,
    display_mode: str,
    color_mode: str,
    style: str,
    bond_order_display_mode: str = "Explicit",
    bond_tube_sides_override: Optional[int] = None,
) -> Optional[vtk.vtkActor]:
    """Build all bonds as one actor."""
    result = make_batched_bond_actor_result(
        mol,
        display_mode,
        color_mode,
        style,
        bond_order_display_mode,
        bond_tube_sides_override=bond_tube_sides_override,
    )
    return result.actor if result is not None else None



def make_batched_bond_silhouette_actor(
    mol: Molecule,
    display_mode: str,
    camera: vtk.vtkCamera,
    style: str = "Default",
    bond_order_display_mode: str = "Explicit",
    *,
    source_polydata: Optional[vtk.vtkPolyData] = None,
    source_n_lines: Optional[int] = None,
) -> Optional[vtk.vtkActor]:
    """Build a separate outline for line mode or the legacy rendering path."""
    if not hasattr(vtk, "vtkPolyDataSilhouette"):
        return None
    if source_polydata is None:
        poly, n_lines = _make_bond_polydata(mol, display_mode, bond_order_display_mode)
    else:
        poly = source_polydata
        n_lines = int(source_n_lines if source_n_lines is not None else poly.GetNumberOfLines())
        startup_mark(
            "bond_geometry_polydata_reused",
            consumer="silhouette",
            segment_count=n_lines,
        )
    if poly is None:
        return None

    if display_mode == "Ball-and-stick" and n_lines <= MAX_TUBE_BONDS:
        tube = vtk.vtkTubeFilter()
        tube.SetInputData(poly)
        tube.SetRadius(0.076 if style == "Matte" else 0.058)
        tube.SetNumberOfSides(18 if style == "Matte" else 20)
        tube.CappingOn()
        tube.Update()
        surface = vtk.vtkPolyData()
        surface.DeepCopy(tube.GetOutput())
    elif display_mode == "Line":
        # vtkPolyDataSilhouette is designed for surfaces.  In line display, keep
        # the outline-emphasis option visible with a thicker black line.
        mapper, _use_tubes = _make_bond_mapper(poly, display_mode, n_lines)
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        prop.SetColor(0.0, 0.0, 0.0)
        prop.LightingOff()
        prop.SetLineWidth(4.0)
        if hasattr(actor, "PickableOff"):
            actor.PickableOff()
        return actor
    else:
        surface = poly

    silhouette = vtk.vtkPolyDataSilhouette()
    silhouette.SetInputData(surface)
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
    prop.SetLineWidth(2.2)
    if hasattr(actor, "PickableOff"):
        actor.PickableOff()
    return actor
