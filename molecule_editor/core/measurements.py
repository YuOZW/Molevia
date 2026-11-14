from __future__ import annotations

from collections import deque
from typing import Iterable, List, Literal, Sequence, Set, Tuple

import numpy as np

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.utils.geometry import as_vec3, clamp, rodrigues_rotate, unit_vector

MoveDistanceMode = Literal["first", "last", "both"]
MoveAngleMode = Literal["first", "middle", "last"]
MoveDihedralMode = Literal["first", "last"]


def distance(a: Atom, b: Atom) -> float:
    return float(np.linalg.norm(as_vec3(b.pos()) - as_vec3(a.pos())))


def angle_deg(a: Atom, b: Atom, c: Atom) -> float:
    ba = as_vec3(a.pos()) - as_vec3(b.pos())
    bc = as_vec3(c.pos()) - as_vec3(b.pos())
    nba = float(np.linalg.norm(ba))
    nbc = float(np.linalg.norm(bc))
    if nba < 1e-12 or nbc < 1e-12:
        return 0.0
    cosang = clamp(float(np.dot(ba, bc)) / (nba * nbc), -1.0, 1.0)
    return float(np.degrees(np.arccos(cosang)))


def _angle_from_points(pa: Sequence[float], pb: Sequence[float], pc: Sequence[float]) -> float:
    ba = as_vec3(pa) - as_vec3(pb)
    bc = as_vec3(pc) - as_vec3(pb)
    nba = float(np.linalg.norm(ba))
    nbc = float(np.linalg.norm(bc))
    if nba < 1e-12 or nbc < 1e-12:
        return 0.0
    cosang = clamp(float(np.dot(ba, bc)) / (nba * nbc), -1.0, 1.0)
    return float(np.degrees(np.arccos(cosang)))


def dihedral_deg(a: Atom, b: Atom, c: Atom, d: Atom) -> float:
    return _dihedral_from_points(a.pos(), b.pos(), c.pos(), d.pos())


def _dihedral_from_points(p0: Sequence[float], p1: Sequence[float], p2: Sequence[float], p3: Sequence[float]) -> float:
    p0, p1, p2, p3 = map(as_vec3, (p0, p1, p2, p3))
    b0 = -(p0 - p1)
    b1 = p2 - p1
    b2 = p3 - p2
    b1u = unit_vector(b1)
    if float(np.linalg.norm(b1u)) < 1e-12:
        return 0.0
    v = b0 - np.dot(b0, b1u) * b1u
    w = b2 - np.dot(b2, b1u) * b1u
    x = float(np.dot(v, w))
    y = float(np.dot(np.cross(b1u, v), w))
    return float(np.degrees(np.arctan2(y, x)))


def _angle_delta_rad(current_deg: float, target_deg: float) -> float:
    return float(np.radians(target_deg - current_deg))


def _dihedral_delta_deg(current_deg: float, target_deg: float) -> float:
    # Shortest signed angular difference in degrees.
    return float((target_deg - current_deg + 180.0) % 360.0 - 180.0)


def _adjacency(mol: Molecule, cut_edges: Iterable[Tuple[int, int]] = ()) -> List[List[int]]:
    n = len(mol.atoms)
    blocked = {tuple(sorted((int(a), int(b)))) for a, b in cut_edges}
    adj: List[List[int]] = [[] for _ in range(n)]
    for bond in mol.bonds:
        i, j = int(bond.i), int(bond.j)
        if i < 0 or j < 0 or i >= n or j >= n:
            continue
        if tuple(sorted((i, j))) in blocked:
            continue
        adj[i].append(j)
        adj[j].append(i)
    return adj


def _component(mol: Molecule, start: int, cut_edges: Iterable[Tuple[int, int]] = ()) -> Set[int]:
    n = len(mol.atoms)
    if start < 0 or start >= n:
        return set()
    adj = _adjacency(mol, cut_edges)
    seen = {int(start)}
    queue: deque[int] = deque([int(start)])
    while queue:
        node = queue.popleft()
        for nb in adj[node]:
            if nb not in seen:
                seen.add(nb)
                queue.append(nb)
    return seen


def _side_group(mol: Molecule, start: int, forbidden_atoms: Iterable[int], cut_edges: Iterable[Tuple[int, int]], include_fragment: bool) -> List[int]:
    if not include_fragment:
        return [int(start)]
    group = _component(mol, int(start), cut_edges)
    forbidden = {int(x) for x in forbidden_atoms}
    # Cyclic structures may remain connected even after the nominal cut. In that case,
    # moving the whole component would not change the requested internal coordinate.
    if group & forbidden:
        return [int(start)]
    return sorted(group)


def _translate_atoms(mol: Molecule, indices: Iterable[int], delta: Sequence[float]) -> None:
    d = as_vec3(delta)
    for idx in dict.fromkeys(int(x) for x in indices):
        atom = mol.atoms[idx]
        atom.set_pos(as_vec3(atom.pos()) + d)


def _rotate_atoms(mol: Molecule, indices: Iterable[int], origin: Sequence[float], axis: Sequence[float], angle_rad: float) -> None:
    o = as_vec3(origin)
    for idx in dict.fromkeys(int(x) for x in indices):
        atom = mol.atoms[idx]
        rel = as_vec3(atom.pos()) - o
        atom.set_pos(o + rodrigues_rotate(rel, axis, angle_rad))


def _pick_dihedral_rotation_sign(
    p_i: np.ndarray,
    p_j: np.ndarray,
    p_k: np.ndarray,
    p_l: np.ndarray,
    move_mode: MoveDihedralMode,
    axis: np.ndarray,
    origin: np.ndarray,
    delta_deg: float,
    target_deg: float,
) -> float:
    """Return a signed radian rotation that moves the chosen side closest to target."""
    if abs(delta_deg) < 1e-10:
        return 0.0
    best_angle = float(np.radians(delta_deg))
    best_error = float("inf")
    for sign in (1.0, -1.0):
        angle = float(np.radians(delta_deg * sign))
        if move_mode == "first":
            new_i = origin + rodrigues_rotate(p_i - origin, axis, angle)
            new_val = _dihedral_from_points(new_i, p_j, p_k, p_l)
        else:
            new_l = origin + rodrigues_rotate(p_l - origin, axis, angle)
            new_val = _dihedral_from_points(p_i, p_j, p_k, new_l)
        err = abs(_dihedral_delta_deg(new_val, target_deg))
        if err < best_error:
            best_error = err
            best_angle = angle
    return best_angle


def set_distance(mol: Molecule, i: int, j: int, new_distance: float) -> None:
    set_distance_ex(mol, i, j, new_distance, move_mode="last", include_fragment=False)


def set_distance_ex(
    mol: Molecule,
    i: int,
    j: int,
    new_distance: float,
    move_mode: MoveDistanceMode = "last",
    include_fragment: bool = False,
) -> None:
    p_i = as_vec3(mol.atoms[i].pos())
    p_j = as_vec3(mol.atoms[j].pos())
    direction = unit_vector(p_j - p_i)
    if float(np.linalg.norm(direction)) < 1e-12:
        direction = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    current = float(np.linalg.norm(p_j - p_i))
    delta_len = max(0.0, float(new_distance)) - current
    cut = [(i, j)]
    if move_mode == "first":
        group_i = _side_group(mol, i, forbidden_atoms=[j], cut_edges=cut, include_fragment=include_fragment)
        _translate_atoms(mol, group_i, -delta_len * direction)
    elif move_mode == "both":
        group_i = _side_group(mol, i, forbidden_atoms=[j], cut_edges=cut, include_fragment=include_fragment)
        group_j = _side_group(mol, j, forbidden_atoms=[i], cut_edges=cut, include_fragment=include_fragment)
        if set(group_i) & set(group_j):
            group_i, group_j = [i], [j]
        _translate_atoms(mol, group_i, -0.5 * delta_len * direction)
        _translate_atoms(mol, group_j, 0.5 * delta_len * direction)
    else:
        group_j = _side_group(mol, j, forbidden_atoms=[i], cut_edges=cut, include_fragment=include_fragment)
        _translate_atoms(mol, group_j, delta_len * direction)


def set_angle(mol: Molecule, i: int, j: int, k: int, new_angle_deg: float) -> None:
    set_angle_ex(mol, i, j, k, new_angle_deg, move_mode="last", include_fragment=False)


def set_angle_ex(
    mol: Molecule,
    i: int,
    j: int,
    k: int,
    new_angle_deg: float,
    move_mode: MoveAngleMode = "last",
    include_fragment: bool = False,
) -> None:
    target = float(clamp(new_angle_deg, 0.0, 180.0))
    p_i = as_vec3(mol.atoms[i].pos())
    p_j = as_vec3(mol.atoms[j].pos())
    p_k = as_vec3(mol.atoms[k].pos())
    current = _angle_from_points(p_i, p_j, p_k)
    delta = _angle_delta_rad(current, target)
    ji = p_i - p_j
    jk = p_k - p_j
    axis = np.cross(ji, jk)
    if float(np.linalg.norm(axis)) < 1e-12:
        axis = np.cross(ji, np.array([0.0, 0.0, 1.0], dtype=np.float64))
        if float(np.linalg.norm(axis)) < 1e-12:
            axis = np.cross(ji, np.array([0.0, 1.0, 0.0], dtype=np.float64))
    if move_mode == "first":
        group = _side_group(mol, i, forbidden_atoms=[j], cut_edges=[(i, j)], include_fragment=include_fragment)
        _rotate_atoms(mol, group, origin=p_j, axis=axis, angle_rad=-delta)
    elif move_mode == "middle":
        # Move the vertex while keeping endpoints fixed. This is not unique; we place the
        # vertex on the current angle plane and the same side of chord i-k.
        chord = p_k - p_i
        chord_len = float(np.linalg.norm(chord))
        if chord_len < 1e-12:
            return
        chord_u = chord / chord_len
        normal = unit_vector(axis)
        perp = unit_vector(np.cross(normal, chord_u))
        if float(np.linalg.norm(perp)) < 1e-12:
            perp = unit_vector(p_j - 0.5 * (p_i + p_k))
        midpoint = 0.5 * (p_i + p_k)
        side_sign = 1.0 if float(np.dot(p_j - midpoint, perp)) >= 0.0 else -1.0
        theta = float(np.radians(clamp(target, 1.0e-3, 179.999)))
        height = chord_len / (2.0 * np.tan(theta / 2.0))
        new_j = midpoint + side_sign * height * perp
        group = _side_group(mol, j, forbidden_atoms=[i, k], cut_edges=[(i, j), (j, k)], include_fragment=include_fragment)
        _translate_atoms(mol, group, new_j - p_j)
    else:
        group = _side_group(mol, k, forbidden_atoms=[j], cut_edges=[(j, k)], include_fragment=include_fragment)
        _rotate_atoms(mol, group, origin=p_j, axis=axis, angle_rad=delta)


def set_dihedral(mol: Molecule, i: int, j: int, k: int, l: int, new_dihedral_deg: float) -> None:
    set_dihedral_ex(mol, i, j, k, l, new_dihedral_deg, move_mode="last", include_fragment=False)


def set_dihedral_ex(
    mol: Molecule,
    i: int,
    j: int,
    k: int,
    l: int,
    new_dihedral_deg: float,
    move_mode: MoveDihedralMode = "last",
    include_fragment: bool = False,
) -> None:
    p_i = as_vec3(mol.atoms[i].pos())
    p_j = as_vec3(mol.atoms[j].pos())
    p_k = as_vec3(mol.atoms[k].pos())
    p_l = as_vec3(mol.atoms[l].pos())
    current = _dihedral_from_points(p_i, p_j, p_k, p_l)
    target = float(new_dihedral_deg)
    delta_deg = _dihedral_delta_deg(current, target)
    axis = p_k - p_j
    if float(np.linalg.norm(axis)) < 1e-12:
        return
    if move_mode == "first":
        origin = p_j
        group = _side_group(mol, i, forbidden_atoms=[k], cut_edges=[(j, k)], include_fragment=include_fragment)
    else:
        origin = p_k
        group = _side_group(mol, l, forbidden_atoms=[j], cut_edges=[(j, k)], include_fragment=include_fragment)
    angle = _pick_dihedral_rotation_sign(p_i, p_j, p_k, p_l, move_mode, axis, origin, delta_deg, target)
    _rotate_atoms(mol, group, origin=origin, axis=axis, angle_rad=angle)
