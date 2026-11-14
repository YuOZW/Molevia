from __future__ import annotations

from collections import deque
from typing import Iterable, List, Sequence, Set

import numpy as np

from molecule_editor.core.measurements import angle_deg, dihedral_deg, distance
from molecule_editor.core.models import Molecule
from molecule_editor.utils.geometry import as_vec3, rodrigues_rotate, unit_vector


def valid_atom_indices(mol: Molecule, indices: Iterable[int]) -> List[int]:
    """Return unique, in-range atom indices while preserving order."""
    n_atoms = len(mol.atoms)
    seen: set[int] = set()
    out: List[int] = []
    for raw in indices:
        try:
            idx = int(raw)
        except Exception:
            continue
        if 0 <= idx < n_atoms and idx not in seen:
            out.append(idx)
            seen.add(idx)
    return out


def molecule_adjacency(mol: Molecule, cut_edges: Iterable[tuple[int, int]] = ()) -> List[List[int]]:
    n_atoms = len(mol.atoms)
    blocked = {tuple(sorted((int(a), int(b)))) for a, b in cut_edges}
    adj: List[List[int]] = [[] for _ in range(n_atoms)]
    for bond in mol.bonds:
        i, j = int(bond.i), int(bond.j)
        if i < 0 or j < 0 or i >= n_atoms or j >= n_atoms:
            continue
        if tuple(sorted((i, j))) in blocked:
            continue
        adj[i].append(j)
        adj[j].append(i)
    return adj


def connected_component_indices(mol: Molecule, start: int, cut_edges: Iterable[tuple[int, int]] = ()) -> List[int]:
    """Return the covalent connected component containing ``start``.

    No valence or sanitization is performed, so this works for partially built
    molecules as well as ordinary molecules.
    """
    n_atoms = len(mol.atoms)
    try:
        start = int(start)
    except Exception:
        return []
    if not (0 <= start < n_atoms):
        return []
    adj = molecule_adjacency(mol, cut_edges=cut_edges)
    seen: Set[int] = {start}
    queue: deque[int] = deque([start])
    while queue:
        i = queue.popleft()
        for j in adj[i]:
            if j not in seen:
                seen.add(j)
                queue.append(j)
    return sorted(seen)


def component_containing_selection(mol: Molecule, selected_indices: Sequence[int]) -> List[int]:
    indices = valid_atom_indices(mol, selected_indices)
    if not indices:
        return []
    return connected_component_indices(mol, indices[0])


def centroid(mol: Molecule, indices: Sequence[int]) -> np.ndarray:
    valid = valid_atom_indices(mol, indices)
    if not valid:
        return np.zeros(3, dtype=np.float64)
    coords = np.asarray([mol.atoms[i].pos() for i in valid], dtype=np.float64)
    return np.mean(coords, axis=0)


def translate_atoms(mol: Molecule, indices: Sequence[int], delta: Sequence[float]) -> List[int]:
    moved = valid_atom_indices(mol, indices)
    d = as_vec3(delta)
    for idx in moved:
        atom = mol.atoms[idx]
        atom.set_pos(as_vec3(atom.pos()) + d)
    return moved


def rotate_atoms(
    mol: Molecule,
    indices: Sequence[int],
    axis: Sequence[float],
    angle_deg_value: float,
    origin: Sequence[float] | None = None,
) -> List[int]:
    moved = valid_atom_indices(mol, indices)
    if not moved:
        return []
    ax = unit_vector(axis)
    if float(np.linalg.norm(ax)) < 1.0e-12:
        return []
    org = as_vec3(origin) if origin is not None else centroid(mol, moved)
    angle_rad = float(np.radians(angle_deg_value))
    for idx in moved:
        atom = mol.atoms[idx]
        rel = as_vec3(atom.pos()) - org
        atom.set_pos(org + rodrigues_rotate(rel, ax, angle_rad))
    return moved


def fragment_on_bond_side(mol: Molecule, anchor: int, other: int) -> List[int]:
    """Return atoms on one side of a bond after cutting that bond.

    If the cut edge is part of a ring and both anchors remain connected, only
    the anchor atom is returned.  This prevents whole-ring rotations that would
    unexpectedly deform the current structure.
    """
    anchor = int(anchor)
    other = int(other)
    group = connected_component_indices(mol, anchor, cut_edges=[(anchor, other)])
    if other in group:
        return [anchor]
    return group


def rotate_bond_axis_side(
    mol: Molecule,
    i: int,
    j: int,
    angle_deg_value: float,
    moving_side: str = "j",
) -> List[int]:
    """Rotate one side of the i-j bond around the bond axis.

    ``moving_side`` may be ``"i"`` or ``"j"``.  The opposite side is fixed.
    """
    i = int(i)
    j = int(j)
    if not (0 <= i < len(mol.atoms) and 0 <= j < len(mol.atoms)) or i == j:
        return []
    p_i = as_vec3(mol.atoms[i].pos())
    p_j = as_vec3(mol.atoms[j].pos())
    axis = p_j - p_i
    if float(np.linalg.norm(axis)) < 1.0e-12:
        return []
    if str(moving_side).lower() == "i":
        group = fragment_on_bond_side(mol, i, j)
        origin = p_i
    else:
        group = fragment_on_bond_side(mol, j, i)
        origin = p_i
    return rotate_atoms(mol, group, axis=axis, angle_deg_value=angle_deg_value, origin=origin)


def internal_coordinate_summary(mol: Molecule, indices: Sequence[int], max_rows: int = 80) -> str:
    """Return a compact Z-matrix-like summary for the selected atom order.

    This is a display helper, not a full Z-matrix generator.  It reports the
    selected atoms in order and uses the previous atoms as references: atom 2
    shows a distance, atom 3 shows distance+angle, and subsequent atoms also
    show a dihedral.
    """
    selected = valid_atom_indices(mol, indices)
    if not selected:
        return "原子を選択すると、選択順にZ-matrix風の内部座標を表示します。"
    shown = selected[: max(1, int(max_rows))]
    lines = [
        "Z-matrix風 内部座標（選択順）",
        "No.  Atom   Ref1      距離/Å     Ref2      角度/°     Ref3      二面角/°",
        "-" * 78,
    ]
    for row, idx in enumerate(shown):
        atom = mol.atoms[idx]
        if row == 0:
            lines.append(f"{idx + 1:>3}  {atom.symbol:<4}")
        elif row == 1:
            a0 = shown[row - 1]
            d = distance(mol.atoms[idx], mol.atoms[a0])
            lines.append(f"{idx + 1:>3}  {atom.symbol:<4}  {a0 + 1:>4}  {d:>11.5f}")
        elif row == 2:
            a1 = shown[row - 1]
            a0 = shown[row - 2]
            d = distance(mol.atoms[idx], mol.atoms[a1])
            ang = angle_deg(mol.atoms[idx], mol.atoms[a1], mol.atoms[a0])
            lines.append(f"{idx + 1:>3}  {atom.symbol:<4}  {a1 + 1:>4}  {d:>11.5f}  {a0 + 1:>4}  {ang:>11.4f}")
        else:
            a1 = shown[row - 1]
            a2 = shown[row - 2]
            a3 = shown[row - 3]
            d = distance(mol.atoms[idx], mol.atoms[a1])
            ang = angle_deg(mol.atoms[idx], mol.atoms[a1], mol.atoms[a2])
            dih = dihedral_deg(mol.atoms[idx], mol.atoms[a1], mol.atoms[a2], mol.atoms[a3])
            lines.append(
                f"{idx + 1:>3}  {atom.symbol:<4}  {a1 + 1:>4}  {d:>11.5f}  {a2 + 1:>4}  {ang:>11.4f}  {a3 + 1:>4}  {dih:>11.4f}"
            )
    if len(selected) > len(shown):
        lines.append(f"... {len(selected) - len(shown)} atoms omitted")
    return "\n".join(lines)
