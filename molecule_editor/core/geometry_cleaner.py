from __future__ import annotations

from dataclasses import dataclass
from collections import deque
from typing import Dict, Iterable, Sequence

import numpy as np

from molecule_editor.config import elements as element_config
from molecule_editor.core.arrays import molecule_positions
from molecule_editor.core.models import AROMATIC_BOND_ORDER, Molecule, normalize_bond_order
from molecule_editor.native import native_module, record_native_call


@dataclass
class CleaningReport:
    success: bool
    message: str
    iterations: int = 0
    initial_energy: float = 0.0
    final_energy: float = 0.0
    max_displacement: float = 0.0
    mean_displacement: float = 0.0


# Common covalent bond lengths used when available.  Unknown combinations fall
# back to covalent radii plus a bond-order scale.  Keys are sorted element pairs.
_COMMON_BOND_LENGTHS: Dict[tuple[str, str, int], float] = {
    ("C", "H", 1): 1.09,
    ("N", "H", 1): 1.01,
    ("O", "H", 1): 0.96,
    ("S", "H", 1): 1.34,
    ("C", "C", 1): 1.54,
    ("C", "C", 2): 1.34,
    ("C", "C", 3): 1.20,
    ("C", "C", AROMATIC_BOND_ORDER): 1.39,
    ("C", "N", 1): 1.47,
    ("C", "N", 2): 1.28,
    ("C", "N", 3): 1.16,
    ("C", "N", AROMATIC_BOND_ORDER): 1.35,
    ("C", "O", 1): 1.43,
    ("C", "O", 2): 1.23,
    ("C", "S", 1): 1.82,
    ("C", "S", 2): 1.60,
    ("C", "F", 1): 1.35,
    ("C", "Cl", 1): 1.77,
    ("C", "Br", 1): 1.94,
    ("C", "I", 1): 2.14,
    ("N", "N", 1): 1.45,
    ("N", "N", 2): 1.25,
    ("N", "O", 1): 1.40,
    ("N", "O", 2): 1.21,
    ("O", "O", 1): 1.48,
    ("P", "O", 1): 1.63,
    ("P", "O", 2): 1.50,
    ("P", "C", 1): 1.84,
    ("S", "O", 1): 1.58,
    ("S", "O", 2): 1.43,
    ("S", "C", 1): 1.82,
}

_BOND_ORDER_LENGTH_SCALE = {
    1: 1.00,
    2: 0.88,
    3: 0.78,
    AROMATIC_BOND_ORDER: 0.93,
}


def _pair_key(symbol_a: str, symbol_b: str, order: int) -> tuple[str, str, int]:
    a, b = sorted((str(symbol_a), str(symbol_b)))
    return a, b, int(order)


def _covalent_radius(symbol: str) -> float:
    try:
        return float(element_config.ELEMENT_CONFIG.covalent_radius(symbol))
    except Exception:
        return 0.77


def _vdw_radius(symbol: str) -> float:
    try:
        return float(element_config.ELEMENT_CONFIG.vdw_radius(symbol))
    except Exception:
        return 1.70


def _target_bond_length(symbol_a: str, symbol_b: str, order: int) -> float:
    order = normalize_bond_order(order)
    key = _pair_key(symbol_a, symbol_b, order)
    if key in _COMMON_BOND_LENGTHS:
        return float(_COMMON_BOND_LENGTHS[key])
    # For a few entries above the natural sorted pair is reversed in source
    # order.  Keep this defensive check for edited tables and future additions.
    reverse_key = (key[1], key[0], key[2])
    if reverse_key in _COMMON_BOND_LENGTHS:
        return float(_COMMON_BOND_LENGTHS[reverse_key])
    radius_sum = _covalent_radius(symbol_a) + _covalent_radius(symbol_b)
    scale = _BOND_ORDER_LENGTH_SCALE.get(order, 1.0)
    return float(np.clip(radius_sum * scale, 0.45, 3.2))


def _rdkit_bond_type(order: int):  # noqa: ANN202 - RDKit type is optional at runtime
    """Return an RDKit bond type for an application bond order."""
    try:
        from rdkit import Chem
    except Exception as exc:  # pragma: no cover - handled by caller/user env
        raise RuntimeError("RDKit がインストールされていません。requirements.txt に従って rdkit を導入してください。") from exc

    order = normalize_bond_order(order)
    if order == 2:
        return Chem.BondType.DOUBLE
    if order == 3:
        return Chem.BondType.TRIPLE
    if order == AROMATIC_BOND_ORDER:
        return Chem.BondType.AROMATIC
    return Chem.BondType.SINGLE


def _build_rdkit_molecule_for_uff(mol: Molecule):  # noqa: ANN202 - RDKit type is optional at runtime
    """Convert the current Molecule to an RDKit molecule without adding atoms.

    The conversion is intentionally conservative: implicit hydrogens are
    disabled so a builder intermediate with insufficient valence keeps the exact
    atom list shown in Molevia.  RDKit is used only as a UFF coordinate optimizer;
    no sanitization step is allowed to add or delete atoms.
    """
    try:
        from rdkit import Chem
        from rdkit.Geometry import Point3D
    except Exception as exc:  # pragma: no cover - handled by caller/user env
        raise RuntimeError("RDKit がインストールされていません。requirements.txt に従って rdkit を導入してください。") from exc

    n = len(mol.atoms)
    if n == 0:
        raise ValueError("分子に原子がありません。")

    positions = molecule_positions(mol, dtype=np.float64)
    if positions.shape != (n, 3) or not np.all(np.isfinite(positions)):
        raise ValueError("座標に不正な値が含まれています。")

    aromatic_atoms: set[int] = set()
    valid_bonds: list[tuple[int, int, int]] = []
    seen: set[tuple[int, int]] = set()
    for bond in mol.bonds:
        i = int(bond.i)
        j = int(bond.j)
        if i == j or i < 0 or j < 0 or i >= n or j >= n:
            continue
        a, b = (i, j) if i < j else (j, i)
        if (a, b) in seen:
            continue
        seen.add((a, b))
        order = normalize_bond_order(bond.order)
        valid_bonds.append((a, b, order))
        if order == AROMATIC_BOND_ORDER:
            aromatic_atoms.add(a)
            aromatic_atoms.add(b)

    rw = Chem.RWMol()
    periodic_table = Chem.GetPeriodicTable()
    for idx, atom in enumerate(mol.atoms):
        symbol = str(atom.symbol).strip()
        try:
            atomic_number = int(periodic_table.GetAtomicNumber(symbol))
        except Exception as exc:
            raise ValueError(f"RDKit が認識できない元素です: {symbol!r}") from exc
        if atomic_number <= 0:
            raise ValueError(f"RDKit が認識できない元素です: {symbol!r}")
        rd_atom = Chem.Atom(atomic_number)
        rd_atom.SetNoImplicit(True)
        rd_atom.SetNumExplicitHs(0)
        rd_atom.SetIsAromatic(idx in aromatic_atoms)
        # Atom.charge in Molevia is often used as an imported partial charge.
        # Do not blindly convert it to a formal charge; doing so would alter the
        # chemistry of many imported files.  UFF itself does not require formal
        # charges for the coordinate minimization used here.
        rw.AddAtom(rd_atom)

    for a, b, order in valid_bonds:
        rw.AddBond(int(a), int(b), _rdkit_bond_type(order))
        rd_bond = rw.GetBondBetweenAtoms(int(a), int(b))
        if rd_bond is not None and order == AROMATIC_BOND_ORDER:
            rd_bond.SetIsAromatic(True)

    rd_mol = rw.GetMol()
    try:
        rd_mol.UpdatePropertyCache(strict=False)
    except Exception:
        # UFF can still handle some unsanitized/incomplete structures.  Keep the
        # failure non-fatal here and let the force-field setup report a precise
        # parameterization error if needed.
        pass

    # Initialize ring/hybridization metadata when possible.  These operations do
    # not add/delete atoms and are safe for under-coordinated builder fragments.
    try:
        Chem.GetSymmSSSR(rd_mol)
    except Exception:
        pass
    try:
        sanitize_ops = (
            Chem.SanitizeFlags.SANITIZE_SYMMRINGS
            | Chem.SanitizeFlags.SANITIZE_SETCONJUGATION
            | Chem.SanitizeFlags.SANITIZE_SETHYBRIDIZATION
        )
        Chem.SanitizeMol(rd_mol, sanitizeOps=sanitize_ops, catchErrors=True)
    except Exception:
        pass

    conf = Chem.Conformer(n)
    conf.Set3D(True)
    for idx, pos in enumerate(positions):
        conf.SetAtomPosition(int(idx), Point3D(float(pos[0]), float(pos[1]), float(pos[2])))
    conf_id = int(rd_mol.AddConformer(conf, assignId=True))
    return rd_mol, conf_id


def _rdkit_uff_forcefield(rd_mol, conf_id: int):  # noqa: ANN001, ANN202 - RDKit type is optional at runtime
    try:
        from rdkit.Chem import AllChem
    except Exception as exc:  # pragma: no cover - handled by caller/user env
        raise RuntimeError("RDKit がインストールされていません。requirements.txt に従って rdkit を導入してください。") from exc

    try:
        return AllChem.UFFGetMoleculeForceField(
            rd_mol,
            confId=int(conf_id),
            ignoreInterfragInteractions=False,
        )
    except TypeError:
        # Older RDKit versions did not expose ignoreInterfragInteractions.
        return AllChem.UFFGetMoleculeForceField(rd_mol, confId=int(conf_id))


def _fallback_direction(i: int, j: int) -> np.ndarray:
    # Deterministic non-axis-aligned direction used when two atoms occupy the
    # exact same coordinates.  This lets the optimizer escape zero-distance
    # singularities without introducing random behavior.
    seed = np.array([
        ((i + 1) * 0.754877666 + (j + 1) * 0.569840291) % 1.0 - 0.5,
        ((i + 1) * 0.438753251 + (j + 1) * 0.951244703) % 1.0 - 0.5,
        ((i + 1) * 0.897913321 + (j + 1) * 0.123456789) % 1.0 - 0.5,
    ], dtype=np.float64)
    norm = float(np.linalg.norm(seed))
    if norm < 1.0e-12:
        return np.array([1.0, 0.0, 0.0], dtype=np.float64)
    return seed / norm


def _safe_diff_and_distance(positions: np.ndarray, i: int, j: int) -> tuple[np.ndarray, float]:
    diff = positions[i] - positions[j]
    r = float(np.linalg.norm(diff))
    if r < 1.0e-8:
        return _fallback_direction(i, j), 1.0e-8
    return diff, r


def _precondition_overlaps(positions: np.ndarray, min_distance: float = 0.05) -> np.ndarray:
    """Apply a tiny deterministic displacement to exactly overlapping atoms."""
    p = np.asarray(positions, dtype=np.float64).copy()
    n = p.shape[0]
    if n < 2:
        return p
    original_centroid = np.mean(p, axis=0)
    from scipy.spatial import cKDTree
    for _pass in range(4):
        moved = False
        tree = cKDTree(p)
        pairs = tree.query_pairs(float(min_distance), output_type="ndarray")
        pairs = np.asarray(pairs, dtype=np.int64).reshape(-1, 2)
        if pairs.size == 0:
            break
        for i_raw, j_raw in pairs:
            i = int(i_raw)
            j = int(j_raw)
            diff = p[i] - p[j]
            r = float(np.linalg.norm(diff))
            if r >= min_distance:
                continue
            direction = _fallback_direction(i, j) if r < 1.0e-10 else diff / r
            shift = 0.5 * (min_distance - r + 0.01) * direction
            p[i] += shift
            p[j] -= shift
            moved = True
        if not moved:
            break
    p += original_centroid - np.mean(p, axis=0)
    return p

def _bond_pairs(mol: Molecule) -> list[tuple[int, int, int, float]]:
    pairs: list[tuple[int, int, int, float]] = []
    n = len(mol.atoms)
    seen: set[tuple[int, int]] = set()
    for bond in mol.bonds:
        i = int(bond.i)
        j = int(bond.j)
        if i == j or i < 0 or j < 0 or i >= n or j >= n:
            continue
        a, b = (i, j) if i < j else (j, i)
        if (a, b) in seen:
            continue
        seen.add((a, b))
        order = normalize_bond_order(bond.order)
        r0 = _target_bond_length(mol.atoms[a].symbol, mol.atoms[b].symbol, order)
        pairs.append((a, b, order, r0))
    return pairs


def _one_three_pairs(neighbors: list[list[tuple[int, int]]]) -> set[tuple[int, int]]:
    pairs: set[tuple[int, int]] = set()
    for center, entries in enumerate(neighbors):
        idxs = [i for i, _order in entries if i != center]
        for pos_a in range(len(idxs)):
            for pos_b in range(pos_a + 1, len(idxs)):
                a, b = sorted((idxs[pos_a], idxs[pos_b]))
                pairs.add((a, b))
    return pairs


def _neighbor_lists(n: int, bonds: Iterable[tuple[int, int, int, float]]) -> list[list[tuple[int, int]]]:
    neighbors: list[list[tuple[int, int]]] = [[] for _ in range(n)]
    for i, j, order, _r0 in bonds:
        neighbors[i].append((j, order))
        neighbors[j].append((i, order))
    return neighbors


def _angle_target_rad(center_symbol: str, center_degree: int, adjacent_orders: Sequence[int]) -> float:
    orders = [normalize_bond_order(o) for o in adjacent_orders]
    effective_orders = [1.5 if o == AROMATIC_BOND_ORDER else float(o) for o in orders]
    max_order = max(effective_orders) if effective_orders else 1.0
    order_sum = sum(effective_orders)
    symbol = str(center_symbol)

    if max_order >= 3.0:
        return float(np.deg2rad(180.0))
    if center_degree <= 2:
        if symbol in {"O", "S", "Se"}:
            return float(np.deg2rad(104.5))
        if symbol in {"N", "P", "As"} and order_sum <= 2.1:
            return float(np.deg2rad(107.0))
        if max_order >= 1.5 or order_sum >= 2.7:
            return float(np.deg2rad(120.0))
        return float(np.deg2rad(109.5))
    if center_degree == 3:
        if max_order >= 1.5 or symbol in {"B"}:
            return float(np.deg2rad(120.0))
        if symbol in {"N", "P", "As"}:
            return float(np.deg2rad(107.0))
        return float(np.deg2rad(109.5))
    if center_degree == 4:
        return float(np.deg2rad(109.5))
    # Hypervalent or metal-coordination environments are too ambiguous for this
    # quick cleaner.  A weak 90 degree target is less destructive than trying to
    # infer a detailed coordination geometry.
    return float(np.deg2rad(90.0))


def _angle_terms(mol: Molecule, neighbors: list[list[tuple[int, int]]]) -> list[tuple[int, int, int, float]]:
    terms: list[tuple[int, int, int, float]] = []
    for center, entries in enumerate(neighbors):
        if len(entries) < 2:
            continue
        center_degree = len(entries)
        adjacent_orders = [order for _idx, order in entries]
        target = _angle_target_rad(mol.atoms[center].symbol, center_degree, adjacent_orders)
        for a_pos in range(len(entries)):
            i, _order_i = entries[a_pos]
            for b_pos in range(a_pos + 1, len(entries)):
                k, _order_k = entries[b_pos]
                terms.append((i, center, k, target))
    return terms


def _shortest_path_excluding_edge(
    adjacency: list[list[int]],
    start: int,
    goal: int,
    excluded_edge: tuple[int, int],
    max_nodes: int = 8,
) -> list[int] | None:
    """Return a short path between two atoms while one bond is ignored."""
    a, b = excluded_edge
    blocked = (a, b) if a < b else (b, a)
    queue: deque[tuple[int, list[int]]] = deque([(int(start), [int(start)])])
    visited = {int(start)}
    while queue:
        current, path = queue.popleft()
        if len(path) > max_nodes:
            continue
        for nxt in adjacency[current]:
            edge = (current, nxt) if current < nxt else (nxt, current)
            if edge == blocked:
                continue
            if nxt == goal:
                return path + [nxt]
            if nxt in visited:
                continue
            visited.add(nxt)
            queue.append((nxt, path + [nxt]))
    return None


def _aromatic_planarity_groups(
    n: int,
    bonds: list[tuple[int, int, int, float]],
    neighbors: list[list[tuple[int, int]]],
) -> list[tuple[tuple[int, ...], tuple[int, ...]]]:
    """Find aromatic ring atoms and optional terminal atoms to keep planar.

    The first tuple defines the atoms used to fit the plane.  The second tuple
    defines atoms penalized against that plane.  Terminal hydrogens directly
    attached to aromatic rings are included so a benzene ring that has puckered
    during rough optimization is pulled back into a flat, chemically reasonable
    arrangement.  This does not require complete valence saturation.
    """
    aromatic_edges: list[tuple[int, int]] = []
    aromatic_adjacency: list[list[int]] = [[] for _ in range(n)]
    for i, j, order, _r0 in bonds:
        if normalize_bond_order(order) != AROMATIC_BOND_ORDER:
            continue
        aromatic_edges.append((i, j))
        aromatic_adjacency[i].append(j)
        aromatic_adjacency[j].append(i)

    if not aromatic_edges:
        return []

    cycles: dict[tuple[int, ...], tuple[int, ...]] = {}
    for i, j in aromatic_edges:
        path = _shortest_path_excluding_edge(aromatic_adjacency, i, j, (i, j), max_nodes=8)
        if path is None:
            continue
        cycle = tuple(sorted(set(path)))
        # Five- to eight-membered aromatic rings cover benzene, pyridine,
        # imidazole-like rings, and simple fused-ring fragments without treating
        # long delocalized chains as a single plane term.
        if 5 <= len(cycle) <= 8:
            cycles[cycle] = cycle

    groups: list[tuple[tuple[int, ...], tuple[int, ...]]] = []
    for ring_atoms in sorted(cycles.values(), key=lambda items: (len(items), items)):
        ring_set = set(ring_atoms)
        planar = set(ring_atoms)
        for idx in ring_atoms:
            for nbr, _order in neighbors[idx]:
                if nbr in ring_set:
                    continue
                # Hydrogens and other terminal substituents attached to an sp2
                # ring atom should remain close to the ring plane.  Non-terminal
                # external atoms are left free to rotate around the sigma bond.
                if len(neighbors[nbr]) <= 1:
                    planar.add(nbr)
        groups.append((tuple(ring_atoms), tuple(sorted(planar))))
    return groups


def _native_planarity_arrays(
    groups: list[tuple[tuple[int, ...], tuple[int, ...]]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return flattened ring/planar atom index arrays for the native cleaner."""
    ring_offsets: list[int] = [0]
    ring_indices: list[int] = []
    planar_offsets: list[int] = [0]
    planar_indices: list[int] = []
    for ring_atoms, planar_atoms in groups:
        ring_indices.extend(int(idx) for idx in ring_atoms)
        ring_offsets.append(len(ring_indices))
        planar_indices.extend(int(idx) for idx in planar_atoms)
        planar_offsets.append(len(planar_indices))
    return (
        np.asarray(ring_offsets, dtype=np.int64),
        np.asarray(ring_indices, dtype=np.int64),
        np.asarray(planar_offsets, dtype=np.int64),
        np.asarray(planar_indices, dtype=np.int64),
    )


def _plane_from_points(points: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    if points.shape[0] < 3:
        return None
    center = np.mean(points, axis=0)
    centered = points - center
    if float(np.linalg.norm(centered)) < 1.0e-10:
        return None
    try:
        _u, _s, vh = np.linalg.svd(centered, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    normal = np.asarray(vh[-1], dtype=np.float64)
    norm = float(np.linalg.norm(normal))
    if norm < 1.0e-12:
        return None
    return center, normal / norm


def _project_aromatic_planarity(
    positions: np.ndarray,
    groups: list[tuple[tuple[int, ...], tuple[int, ...]]],
    *,
    ring_blend: float = 0.98,
    terminal_blend: float = 0.85,
    passes: int = 2,
) -> np.ndarray:
    """Project aromatic ring atoms back onto their best-fit plane.

    This final lightweight projection fixes the common failure mode where a
    benzene ring becomes non-planar during clash relief and the soft force-field
    terms alone have difficulty returning it to an exactly planar structure.
    """
    if not groups:
        return np.asarray(positions, dtype=np.float64).copy()
    p = np.asarray(positions, dtype=np.float64).copy()
    for _ in range(max(1, int(passes))):
        for ring_atoms, planar_atoms in groups:
            plane = _plane_from_points(p[list(ring_atoms)])
            if plane is None:
                continue
            center, normal = plane
            ring_set = set(ring_atoms)
            for idx in planar_atoms:
                dist = float(np.dot(p[idx] - center, normal))
                blend = ring_blend if idx in ring_set else terminal_blend
                p[idx] -= float(blend) * dist * normal
    return p


def _normalize_index_set(indices, n: int) -> set[int]:
    out: set[int] = set()
    if indices is None:
        return out
    try:
        iterator = list(indices)
    except TypeError:
        iterator = [indices]
    for raw in iterator:
        try:
            idx = int(raw)
        except Exception:
            continue
        if 0 <= idx < int(n):
            out.add(idx)
    return out


def quick_clean_geometry(
    mol: Molecule,
    *,
    max_iterations: int = 180,
    strength: str = "normal",
    fixed_atom_indices: Iterable[int] | None = None,
    mobile_atom_indices: Iterable[int] | None = None,
) -> tuple[np.ndarray, CleaningReport]:
    """Return cleaned coordinates for *mol* using a small internal force field.

    The cleaner intentionally does not validate valence or add/remove atoms, so
    under-coordinated intermediates created during structure building can still
    be optimized.  Only the current atom list, current coordinates, and current
    bonds are used.
    """
    n = len(mol.atoms)
    if n == 0:
        raise ValueError("分子に原子がありません。")
    original_positions = molecule_positions(mol, dtype=np.float64)
    if original_positions.shape != (n, 3) or not np.all(np.isfinite(original_positions)):
        raise ValueError("座標に不正な値が含まれています。")
    explicit_fixed = _normalize_index_set(fixed_atom_indices, n)
    mobile_set = _normalize_index_set(mobile_atom_indices, n) if mobile_atom_indices is not None else set(range(n))
    fixed_indices = set(explicit_fixed) | (set(range(n)) - set(mobile_set))
    if len(fixed_indices) >= n:
        report = CleaningReport(True, "すべての原子が固定されているため座標変更はありません。", 0, 0.0, 0.0, 0.0, 0.0)
        return original_positions.copy(), report

    start = _precondition_overlaps(original_positions)
    if fixed_indices:
        for idx in fixed_indices:
            start[idx] = original_positions[idx]
    if n == 1:
        report = CleaningReport(True, "原子が1個のため座標変更はありません。", 0, 0.0, 0.0, 0.0, 0.0)
        return original_positions.copy(), report

    bonds = _bond_pairs(mol)
    neighbors = _neighbor_lists(n, bonds)
    angle_terms = _angle_terms(mol, neighbors)
    bonded_pairs = {(i, j) if i < j else (j, i) for i, j, _order, _r0 in bonds}
    one_three = _one_three_pairs(neighbors)
    aromatic_planarity_groups = _aromatic_planarity_groups(n, bonds, neighbors)

    strength = str(strength or "normal").lower()
    if strength in {"weak", "light", "gentle"}:
        k_bond, k_angle, k_nonbond, k_planarity, k_anchor, max_move = 6.0, 0.10, 1.2, 2.0, 0.020, 1.25
    elif strength in {"strong", "hard"}:
        k_bond, k_angle, k_nonbond, k_planarity, k_anchor, max_move = 14.0, 0.32, 2.8, 7.0, 0.006, 3.00
    else:
        k_bond, k_angle, k_nonbond, k_planarity, k_anchor, max_move = 9.0, 0.18, 1.8, 4.0, 0.010, 2.00

    # No valence-dependent checks are made.  Missing hydrogens or dangling atoms
    # simply reduce the number of bond/angle terms and do not abort the cleanup.
    vdw = np.asarray([_vdw_radius(atom.symbol) for atom in mol.atoms], dtype=np.float64)
    max_vdw = float(np.max(vdw)) if vdw.size else 1.70
    nonbond_cutoff = float(np.clip(min(2.45, 0.72 * (2.0 * max_vdw)), 1.2, 2.6))
    from scipy.spatial import cKDTree

    x0 = start.reshape(-1).copy()
    fixed_coord_indices = {3 * idx + axis for idx in fixed_indices for axis in range(3)}
    bounds = []
    for coord_index, v in enumerate(x0):
        if coord_index in fixed_coord_indices:
            bounds.append((float(v - 1.0e-12), float(v + 1.0e-12)))
        else:
            bounds.append((float(v - max_move), float(v + max_move)))

    native = native_module()
    native_bonds = np.asarray([(float(i), float(j), float(order), float(r0)) for i, j, order, r0 in bonds], dtype=np.float64).reshape((-1, 4))
    native_angles = np.asarray([(float(i), float(j), float(k), float(theta0)) for i, j, k, theta0 in angle_terms], dtype=np.float64).reshape((-1, 4))
    native_bonded = np.asarray(sorted(bonded_pairs), dtype=np.int64).reshape((-1, 2))
    native_one_three = np.asarray(sorted(one_three), dtype=np.int64).reshape((-1, 2))
    native_fixed = np.asarray(sorted(fixed_indices), dtype=np.int64)
    (
        native_planarity_ring_offsets,
        native_planarity_ring_indices,
        native_planarity_planar_offsets,
        native_planarity_planar_indices,
    ) = _native_planarity_arrays(aromatic_planarity_groups)
    use_native_energy = native is not None

    def energy_and_grad(x: np.ndarray) -> tuple[float, np.ndarray]:
        if use_native_energy:
            try:
                result = native.quick_clean_energy_gradient(
                    np.asarray(x, dtype=np.float64),
                    start,
                    native_bonds,
                    native_angles,
                    vdw,
                    native_bonded,
                    native_one_three,
                    native_fixed,
                    native_planarity_ring_offsets,
                    native_planarity_ring_indices,
                    native_planarity_planar_offsets,
                    native_planarity_planar_indices,
                    float(k_bond),
                    float(k_angle),
                    float(k_nonbond),
                    float(k_anchor),
                    float(k_planarity),
                    float(nonbond_cutoff),
                )
                record_native_call("quick_clean_energy_gradient", "native")
                return result
            except Exception:
                record_native_call("quick_clean_energy_gradient", "error_fallback")
                pass
        if not use_native_energy:
            record_native_call("quick_clean_energy_gradient", "fallback")
        p = x.reshape(n, 3)
        grad = np.zeros_like(p)
        energy = 0.0

        # Harmonic bond-length correction.
        for i, j, order, r0 in bonds:
            diff, r = _safe_diff_and_distance(p, i, j)
            unit = diff / r
            delta = r - r0
            # Keep aromatic/double/triple bonds slightly stiffer.
            order_factor = 1.0 + 0.25 * max(0.0, (1.5 if order == AROMATIC_BOND_ORDER else float(order)) - 1.0)
            kk = k_bond * order_factor
            energy += 0.5 * kk * delta * delta
            g = kk * delta * unit
            grad[i] += g
            grad[j] -= g

        # Weak angle regularization.  This is deliberately soft to avoid forcing
        # invalid/incomplete builder intermediates into an over-specific geometry.
        if angle_terms:
            for i, j, k, theta0 in angle_terms:
                a = p[i] - p[j]
                b = p[k] - p[j]
                ra = float(np.linalg.norm(a))
                rb = float(np.linalg.norm(b))
                if ra < 1.0e-8 or rb < 1.0e-8:
                    continue
                u = a / ra
                v = b / rb
                c = float(np.clip(np.dot(u, v), -0.999999, 0.999999))
                theta = float(np.arccos(c))
                sin_theta = float(np.sqrt(max(1.0e-12, 1.0 - c * c)))
                delta = theta - theta0
                energy += 0.5 * k_angle * delta * delta
                pref = k_angle * delta
                gi = pref * (c * u - v) / (ra * sin_theta)
                gk = pref * (c * v - u) / (rb * sin_theta)
                grad[i] += gi
                grad[k] += gk
                grad[j] -= gi + gk

        # Aromatic ring planarity.  The plane is refit at each step, and the
        # resulting normal is used as a stable approximate gradient.  This term
        # is intentionally limited to aromatic cycles so incomplete builder
        # intermediates and non-aromatic rings are not over-constrained.
        if aromatic_planarity_groups:
            for ring_atoms, planar_atoms in aromatic_planarity_groups:
                plane = _plane_from_points(p[list(ring_atoms)])
                if plane is None:
                    continue
                center, normal = plane
                ring_set = set(ring_atoms)
                for idx in planar_atoms:
                    dist = float(np.dot(p[idx] - center, normal))
                    local_k = k_planarity if idx in ring_set else 0.35 * k_planarity
                    energy += 0.5 * local_k * dist * dist
                    grad[idx] += local_k * dist * normal

        # Short-range nonbonded clash relief.  1-2 pairs are excluded; 1-3
        # interactions are included at reduced weight so crowded angles can open
        # slightly without overwhelming the angle term.
        if nonbond_cutoff > 0.0:
            tree = cKDTree(p)
            close_pairs = tree.query_pairs(nonbond_cutoff, output_type="ndarray")
            close_pairs = np.asarray(close_pairs, dtype=np.int64).reshape(-1, 2)
            for i_raw, j_raw in close_pairs:
                i = int(i_raw)
                j = int(j_raw)
                pair = (i, j) if i < j else (j, i)
                if pair in bonded_pairs:
                    continue
                target = float(min(2.45, 0.72 * (vdw[i] + vdw[j])))
                if pair in one_three:
                    target *= 0.82
                    local_k = k_nonbond * 0.35
                else:
                    local_k = k_nonbond
                diff, r = _safe_diff_and_distance(p, i, j)
                if r >= target:
                    continue
                unit = diff / r
                delta = r - target
                energy += 0.5 * local_k * delta * delta
                g = local_k * delta * unit
                grad[i] += g
                grad[j] -= g

        # A very weak positional anchor prevents the rough optimizer from
        # rearranging already reasonable structures while still allowing clash
        # relief and bond-length correction.
        disp = p - start
        energy += 0.5 * k_anchor * float(np.einsum("ij,ij->", disp, disp))
        grad += k_anchor * disp

        if fixed_indices:
            for idx in fixed_indices:
                grad[idx, :] = 0.0

        if not np.isfinite(energy) or not np.all(np.isfinite(grad)):
            # Returning a large finite value lets scipy stop cleanly instead of
            # propagating NaN through the GUI call stack.
            return 1.0e30, np.zeros_like(x)
        return float(energy), grad.reshape(-1)

    initial_energy, _initial_grad = energy_and_grad(x0)
    from scipy.optimize import minimize
    result = minimize(
        energy_and_grad,
        x0,
        method="L-BFGS-B",
        jac=True,
        bounds=bounds,
        options={
            "maxiter": int(max(1, max_iterations)),
            "ftol": 1.0e-8,
            "gtol": 1.0e-5,
            "maxls": 24,
        },
    )

    if result.x is None or not np.all(np.isfinite(result.x)):
        report = CleaningReport(False, "最適化に失敗しました。", 0, float(initial_energy), float(initial_energy), 0.0, 0.0)
        return original_positions.copy(), report

    cleaned = np.asarray(result.x, dtype=np.float64).reshape(n, 3)
    if aromatic_planarity_groups:
        cleaned = _project_aromatic_planarity(cleaned, aromatic_planarity_groups)
    if fixed_indices:
        for idx in fixed_indices:
            cleaned[idx] = original_positions[idx]
    else:
        # Preserve the original centroid.  The internal model contains only relative
        # geometry terms, so translating the result back avoids view-center drift.
        cleaned += np.mean(original_positions, axis=0) - np.mean(cleaned, axis=0)
    final_energy, _final_grad = energy_and_grad(cleaned.reshape(-1))
    displacements = np.linalg.norm(cleaned - original_positions, axis=1)
    report = CleaningReport(
        success=bool(result.success or final_energy < initial_energy),
        message=str(result.message),
        iterations=int(getattr(result, "nit", 0) or 0),
        initial_energy=float(initial_energy),
        final_energy=float(final_energy),
        max_displacement=float(np.max(displacements)) if displacements.size else 0.0,
        mean_displacement=float(np.mean(displacements)) if displacements.size else 0.0,
    )
    return cleaned, report


def quick_clean_geometry_rdkit_uff(
    mol: Molecule,
    *,
    max_iterations: int = 500,
    fixed_atom_indices: Iterable[int] | None = None,
) -> tuple[np.ndarray, CleaningReport]:
    """Return UFF-optimized coordinates using RDKit.

    This refinement is used after the internal quick cleaner.  Unlike the
    internal quick cleaner, the potential and parameters are RDKit UFF.  The
    Molevia atom list is preserved exactly: implicit hydrogens are disabled and
    the output contains one coordinate for each current atom.  Therefore the
    function can be applied to structures that are not valence-saturated, as
    long as RDKit can assign UFF parameters to the existing atoms and bonds.
    """
    n = len(mol.atoms)
    if n == 0:
        raise ValueError("分子に原子がありません。")
    original_positions = molecule_positions(mol, dtype=np.float64)
    if original_positions.shape != (n, 3) or not np.all(np.isfinite(original_positions)):
        raise ValueError("座標に不正な値が含まれています。")
    fixed_indices = _normalize_index_set(fixed_atom_indices, n)
    if n == 1:
        report = CleaningReport(True, "原子が1個のため座標変更はありません。", 0, 0.0, 0.0, 0.0, 0.0)
        return original_positions.copy(), report
    if len(fixed_indices) >= n:
        report = CleaningReport(True, "すべての原子が固定されているため座標変更はありません。", 0, 0.0, 0.0, 0.0, 0.0)
        return original_positions.copy(), report

    rd_mol, conf_id = _build_rdkit_molecule_for_uff(mol)

    try:
        from rdkit.Chem import AllChem
    except Exception as exc:  # pragma: no cover - handled by caller/user env
        raise RuntimeError("RDKit がインストールされていません。requirements.txt に従って rdkit を導入してください。") from exc

    try:
        has_all_params = bool(AllChem.UFFHasAllMoleculeParams(rd_mol))
    except Exception:
        # Some unsanitized/incomplete structures can still produce a force
        # field even when the parameter precheck itself is not available.
        has_all_params = True

    if not has_all_params:
        raise ValueError(
            "RDKit UFF のパラメータを割り当てられない原子または結合が含まれています。"
            "金属、特殊元素、または不正な結合状態ではRDKit UFF refinement を実行できない場合があります。"
        )

    try:
        ff = _rdkit_uff_forcefield(rd_mol, conf_id)
        if ff is None:
            raise ValueError("RDKit UFF force field を作成できませんでした。")
        for idx in sorted(fixed_indices):
            try:
                ff.AddFixedPoint(int(idx))
            except Exception:
                pass
        ff.Initialize()
        initial_energy = float(ff.CalcEnergy())
        status = int(ff.Minimize(maxIts=int(max(1, max_iterations))))
        final_energy = float(ff.CalcEnergy())
    except Exception as exc:
        raise ValueError(f"RDKit UFF による構造最適化に失敗しました: {exc}") from exc

    conf = rd_mol.GetConformer(int(conf_id))
    cleaned = np.zeros((n, 3), dtype=np.float64)
    for idx in range(n):
        pos = conf.GetAtomPosition(int(idx))
        cleaned[idx] = (float(pos.x), float(pos.y), float(pos.z))

    if cleaned.shape != (n, 3) or not np.all(np.isfinite(cleaned)):
        report = CleaningReport(False, "RDKit UFF の最適化結果に不正な座標が含まれています。", 0, 0.0, 0.0, 0.0, 0.0)
        return original_positions.copy(), report

    if fixed_indices:
        for idx in fixed_indices:
            cleaned[idx] = original_positions[idx]
    else:
        # Preserve the original centroid.  UFF is translationally invariant, but the
        # small correction avoids apparent view-center drift after cleanup.
        cleaned += np.mean(original_positions, axis=0) - np.mean(cleaned, axis=0)
    displacements = np.linalg.norm(cleaned - original_positions, axis=1)
    converged = status == 0
    report = CleaningReport(
        success=True,
        message="RDKit UFF は収束しました。" if converged else "RDKit UFF は最大反復回数内では完全収束していません。",
        iterations=int(max(1, max_iterations)),
        initial_energy=float(initial_energy),
        final_energy=float(final_energy),
        max_displacement=float(np.max(displacements)) if displacements.size else 0.0,
        mean_displacement=float(np.mean(displacements)) if displacements.size else 0.0,
    )
    return cleaned, report


def _rdkit_mmff_forcefield(rd_mol, conf_id: int):  # noqa: ANN001, ANN202 - RDKit type is optional at runtime
    try:
        from rdkit.Chem import AllChem
    except Exception as exc:  # pragma: no cover - handled by caller/user env
        raise RuntimeError("RDKit がインストールされていません。requirements.txt に従って rdkit を導入してください。") from exc

    props = AllChem.MMFFGetMoleculeProperties(rd_mol, mmffVariant="MMFF94")
    if props is None:
        raise ValueError("RDKit MMFF94 のパラメータを割り当てられませんでした。")
    return AllChem.MMFFGetMoleculeForceField(rd_mol, props, confId=int(conf_id))


def quick_clean_geometry_rdkit_mmff(
    mol: Molecule,
    *,
    max_iterations: int = 500,
    fixed_atom_indices: Iterable[int] | None = None,
) -> tuple[np.ndarray, CleaningReport]:
    """Return MMFF94-optimized coordinates using RDKit when possible."""
    n = len(mol.atoms)
    if n == 0:
        raise ValueError("分子に原子がありません。")
    original_positions = molecule_positions(mol, dtype=np.float64)
    if original_positions.shape != (n, 3) or not np.all(np.isfinite(original_positions)):
        raise ValueError("座標に不正な値が含まれています。")
    fixed_indices = _normalize_index_set(fixed_atom_indices, n)
    if n == 1:
        report = CleaningReport(True, "原子が1個のため座標変更はありません。", 0, 0.0, 0.0, 0.0, 0.0)
        return original_positions.copy(), report
    if len(fixed_indices) >= n:
        report = CleaningReport(True, "すべての原子が固定されているため座標変更はありません。", 0, 0.0, 0.0, 0.0, 0.0)
        return original_positions.copy(), report

    rd_mol, conf_id = _build_rdkit_molecule_for_uff(mol)

    try:
        from rdkit.Chem import AllChem
    except Exception as exc:  # pragma: no cover - handled by caller/user env
        raise RuntimeError("RDKit がインストールされていません。requirements.txt に従って rdkit を導入してください。") from exc

    try:
        has_all_params = bool(AllChem.MMFFHasAllMoleculeParams(rd_mol))
    except Exception:
        has_all_params = True
    if not has_all_params:
        raise ValueError("RDKit MMFF94 のパラメータを割り当てられない原子または結合が含まれています。")

    try:
        ff = _rdkit_mmff_forcefield(rd_mol, conf_id)
        if ff is None:
            raise ValueError("RDKit MMFF94 force field を作成できませんでした。")
        for idx in sorted(fixed_indices):
            try:
                ff.AddFixedPoint(int(idx))
            except Exception:
                pass
        ff.Initialize()
        initial_energy = float(ff.CalcEnergy())
        status = int(ff.Minimize(maxIts=int(max(1, max_iterations))))
        final_energy = float(ff.CalcEnergy())
    except Exception as exc:
        raise ValueError(f"RDKit MMFF94 による構造最適化に失敗しました: {exc}") from exc

    conf = rd_mol.GetConformer(int(conf_id))
    cleaned = np.zeros((n, 3), dtype=np.float64)
    for idx in range(n):
        pos = conf.GetAtomPosition(int(idx))
        cleaned[idx] = (float(pos.x), float(pos.y), float(pos.z))

    if cleaned.shape != (n, 3) or not np.all(np.isfinite(cleaned)):
        report = CleaningReport(False, "RDKit MMFF94 の最適化結果に不正な座標が含まれています。", 0, 0.0, 0.0, 0.0, 0.0)
        return original_positions.copy(), report

    if fixed_indices:
        for idx in fixed_indices:
            cleaned[idx] = original_positions[idx]
    else:
        cleaned += np.mean(original_positions, axis=0) - np.mean(cleaned, axis=0)
    displacements = np.linalg.norm(cleaned - original_positions, axis=1)
    converged = status == 0
    report = CleaningReport(
        success=True,
        message="RDKit MMFF94 は収束しました。" if converged else "RDKit MMFF94 は最大反復回数内では完全収束していません。",
        iterations=int(max(1, max_iterations)),
        initial_energy=float(initial_energy),
        final_energy=float(final_energy),
        max_displacement=float(np.max(displacements)) if displacements.size else 0.0,
        mean_displacement=float(np.mean(displacements)) if displacements.size else 0.0,
    )
    return cleaned, report


def rdkit_embed_geometry(
    mol: Molecule,
    *,
    random_seed: int = 61453,
    max_attempts: int = 1000,
) -> tuple[np.ndarray, CleaningReport]:
    """Generate a fresh 3D geometry for the current atom/bond graph with RDKit ETKDG."""
    n = len(mol.atoms)
    if n == 0:
        raise ValueError("分子に原子がありません。")
    rd_mol, conf_id = _build_rdkit_molecule_for_uff(mol)
    try:
        from rdkit.Chem import AllChem
    except Exception as exc:  # pragma: no cover - handled by caller/user env
        raise RuntimeError("RDKit がインストールされていません。requirements.txt に従って rdkit を導入してください。") from exc
    try:
        rd_mol.RemoveAllConformers()
        params = AllChem.ETKDGv3()
        params.randomSeed = int(random_seed)
        params.maxAttempts = int(max(1, max_attempts))
        params.useRandomCoords = True
        new_conf_id = int(AllChem.EmbedMolecule(rd_mol, params))
        if new_conf_id < 0:
            raise ValueError("RDKit ETKDG が3D座標を生成できませんでした。")
        conf_id = new_conf_id
    except Exception as exc:
        raise ValueError(f"RDKit ETKDG による3D構造生成に失敗しました: {exc}") from exc

    conf = rd_mol.GetConformer(int(conf_id))
    positions = np.zeros((n, 3), dtype=np.float64)
    for idx in range(n):
        pos = conf.GetAtomPosition(int(idx))
        positions[idx] = (float(pos.x), float(pos.y), float(pos.z))
    original_positions = molecule_positions(mol, dtype=np.float64)
    positions += np.mean(original_positions, axis=0) - np.mean(positions, axis=0)
    disp = np.linalg.norm(positions - original_positions, axis=1) if original_positions.shape == positions.shape else np.array([], dtype=float)
    return positions, CleaningReport(
        True,
        "RDKit ETKDGで3D座標を生成しました。",
        1,
        0.0,
        0.0,
        float(np.max(disp)) if disp.size else 0.0,
        float(np.mean(disp)) if disp.size else 0.0,
    )


def rdkit_best_conformer_geometry(
    mol: Molecule,
    *,
    num_conformers: int = 20,
    method: str = "MMFF94",
    max_iterations: int = 300,
    random_seed: int = 61453,
) -> tuple[np.ndarray, CleaningReport, list[float]]:
    """Generate conformers with ETKDG, optimize them, and return the lowest-energy one."""
    n = len(mol.atoms)
    if n == 0:
        raise ValueError("分子に原子がありません。")
    if n == 1:
        positions = molecule_positions(mol, dtype=np.float64)
        return positions, CleaningReport(True, "原子が1個のため配座生成はスキップしました。", 0), [0.0]
    rd_mol, _conf_id = _build_rdkit_molecule_for_uff(mol)
    try:
        from rdkit.Chem import AllChem
    except Exception as exc:  # pragma: no cover - handled by caller/user env
        raise RuntimeError("RDKit がインストールされていません。requirements.txt に従って rdkit を導入してください。") from exc

    rd_mol.RemoveAllConformers()
    params = AllChem.ETKDGv3()
    params.randomSeed = int(random_seed)
    params.useRandomCoords = True
    conf_ids = list(AllChem.EmbedMultipleConfs(rd_mol, numConfs=int(max(1, num_conformers)), params=params))
    if not conf_ids:
        raise ValueError("RDKit ETKDG が配座を生成できませんでした。")

    energies: list[float] = []
    best_energy: float | None = None
    best_conf_id = int(conf_ids[0])
    method_key = str(method or "MMFF94").upper()
    for conf_id in conf_ids:
        conf_id = int(conf_id)
        try:
            if method_key.startswith("UFF"):
                ff = _rdkit_uff_forcefield(rd_mol, conf_id)
            else:
                ff = _rdkit_mmff_forcefield(rd_mol, conf_id)
            if ff is None:
                continue
            ff.Initialize()
            ff.Minimize(maxIts=int(max(1, max_iterations)))
            energy = float(ff.CalcEnergy())
        except Exception:
            continue
        energies.append(energy)
        if best_energy is None or energy < best_energy:
            best_energy = energy
            best_conf_id = conf_id

    if best_energy is None:
        raise ValueError(f"RDKit {method} で配座最適化できませんでした。")

    conf = rd_mol.GetConformer(int(best_conf_id))
    positions = np.zeros((n, 3), dtype=np.float64)
    for idx in range(n):
        pos = conf.GetAtomPosition(int(idx))
        positions[idx] = (float(pos.x), float(pos.y), float(pos.z))
    original_positions = molecule_positions(mol, dtype=np.float64)
    positions += np.mean(original_positions, axis=0) - np.mean(positions, axis=0)
    disp = np.linalg.norm(positions - original_positions, axis=1) if original_positions.shape == positions.shape else np.array([], dtype=float)
    report = CleaningReport(
        True,
        f"RDKit ETKDGで{len(conf_ids)}配座を生成し、{method}で最低エネルギー配座を選択しました。",
        int(len(conf_ids)),
        float(energies[0]) if energies else 0.0,
        float(best_energy),
        float(np.max(disp)) if disp.size else 0.0,
        float(np.mean(disp)) if disp.size else 0.0,
    )
    return positions, report, energies

from molecule_editor.core.local_quick_clean import LocalQuickCleanPlan, LocalQuickCleanResult, apply_local_quick_clean, local_quick_clean_geometry, local_quick_clean_plan  # noqa: E402
