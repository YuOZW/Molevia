from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

import numpy as np

from molecule_editor.config import elements as element_config
from molecule_editor.core.models import Atom, Bond, Molecule, bond_effective_valence_order, normalize_bond_order
from molecule_editor.utils.geometry import unit_vector

if TYPE_CHECKING:
    from molecule_editor.gui.structure_builder import BuildingBlock


def _covalent_radius(symbol: str) -> float:
    try:
        return float(element_config.ELEMENT_CONFIG.covalent_radius(symbol))
    except Exception:
        return 0.77


def _bond_length(symbol_a: str, symbol_b: str, order: int = 1) -> float:
    base = _covalent_radius(symbol_a) + _covalent_radius(symbol_b)
    factor = {1: 1.00, 2: 0.88, 3: 0.78, 4: 0.93}.get(normalize_bond_order(order), 1.00)
    return max(0.35, base * factor)

def _bond_neighbors(mol: Molecule, atom_index: int) -> list[int]:
    out: list[int] = []
    for bond in mol.bonds:
        if int(bond.i) == atom_index:
            out.append(int(bond.j))
        elif int(bond.j) == atom_index:
            out.append(int(bond.i))
    return out


def _bond_neighbors_with_order(mol: Molecule, atom_index: int) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for bond in mol.bonds:
        if int(bond.i) == int(atom_index):
            out.append((int(bond.j), int(bond.order)))
        elif int(bond.j) == int(atom_index):
            out.append((int(bond.i), int(bond.order)))
    return out


def _terminal_hydrogen_neighbors(mol: Molecule, atom_index: int) -> list[int]:
    atom_index = int(atom_index)
    out: list[int] = []
    for nb in _bond_neighbors(mol, atom_index):
        if (
            0 <= nb < len(mol.atoms)
            and mol.atoms[nb].symbol.upper() == "H"
            and len(_bond_neighbors(mol, nb)) <= 1
        ):
            out.append(nb)
    return out


def relayout_terminal_hydrogens(mol: Molecule, atom_index: int) -> None:
    """Reposition all terminal hydrogens attached to atom_index together."""
    atom_index = int(atom_index)
    if atom_index < 0 or atom_index >= len(mol.atoms):
        return

    h_indices = _terminal_hydrogen_neighbors(mol, atom_index)
    if not h_indices:
        return

    center = np.asarray(mol.atoms[atom_index].pos(), dtype=np.float64)
    heavy_dirs: list[np.ndarray] = []
    for nb in _bond_neighbors(mol, atom_index):
        if nb in h_indices or not (0 <= nb < len(mol.atoms)):
            continue
        v = np.asarray(mol.atoms[nb].pos(), dtype=np.float64) - center
        if float(np.linalg.norm(v)) > 1.0e-8:
            heavy_dirs.append(unit_vector(v))

    dirs = _hydrogen_directions(heavy_dirs, len(h_indices), mol.atoms[atom_index].symbol)
    length = _bond_length(mol.atoms[atom_index].symbol, "H", 1)
    for h_idx, direction in zip(h_indices, dirs):
        p = center + direction * length
        mol.atoms[h_idx].set_pos((float(p[0]), float(p[1]), float(p[2])))


def add_hydrogen_to_atom(mol: Molecule, atom_index: int) -> Optional[int]:
    """Increase the selected atom valence by adding one terminal H."""
    atom_index = int(atom_index)
    if atom_index < 0 or atom_index >= len(mol.atoms):
        return None
    center = np.asarray(mol.atoms[atom_index].pos(), dtype=np.float64)
    h_idx = len(mol.atoms)
    # Temporary position; all terminal hydrogens are relaid out below.
    mol.atoms.append(Atom("H", float(center[0]), float(center[1]), float(center[2]), 0.0))
    mol.bonds.append(Bond(atom_index, h_idx, 1))
    relayout_terminal_hydrogens(mol, atom_index)
    mol.modified = True
    return h_idx


def terminal_hydrogen_to_remove(mol: Molecule, atom_index: int) -> Optional[int]:
    """Return a terminal H to remove for valence-down operation."""
    atom_index = int(atom_index)
    if atom_index < 0 or atom_index >= len(mol.atoms):
        return None
    neighbors = _bond_neighbors(mol, atom_index)
    if mol.atoms[atom_index].symbol.upper() == "H" and len(neighbors) <= 1:
        return atom_index
    h_indices = _terminal_hydrogen_neighbors(mol, atom_index)
    return h_indices[-1] if h_indices else None


def remove_hydrogen_from_atom(mol: Molecule, atom_index: int) -> bool:
    """Decrease valence by removing one terminal H and relayout remaining H atoms."""
    atom_index = int(atom_index)
    h_idx = terminal_hydrogen_to_remove(mol, atom_index)
    if h_idx is None or h_idx < 0 or h_idx >= len(mol.atoms):
        return False

    parent_idx: Optional[int] = None
    for nb in _bond_neighbors(mol, h_idx):
        if nb != h_idx and 0 <= nb < len(mol.atoms):
            parent_idx = nb
            break
    if parent_idx is None and 0 <= atom_index < len(mol.atoms) and atom_index != h_idx:
        parent_idx = atom_index

    remove_set = {int(h_idx)}
    old_to_new: dict[int, int] = {}
    new_atoms: list[Atom] = []
    for old_idx, atom in enumerate(mol.atoms):
        if old_idx in remove_set:
            continue
        old_to_new[old_idx] = len(new_atoms)
        new_atoms.append(atom)

    new_bonds: list[Bond] = []
    for bond in mol.bonds:
        if bond.i in remove_set or bond.j in remove_set:
            continue
        if bond.i in old_to_new and bond.j in old_to_new:
            new_bonds.append(Bond(old_to_new[bond.i], old_to_new[bond.j], bond.order))

    mol.atoms = new_atoms
    mol.bonds = new_bonds
    mol.modified = True

    if parent_idx is not None and parent_idx in old_to_new:
        relayout_terminal_hydrogens(mol, old_to_new[parent_idx])
    return True


def _orthonormal_basis(primary: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    e1 = unit_vector(primary)
    if float(np.linalg.norm(e1)) < 1.0e-10:
        e1 = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    ref = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    if abs(float(np.dot(e1, ref))) > 0.9:
        ref = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    e2 = unit_vector(np.cross(e1, ref))
    e3 = unit_vector(np.cross(e1, e2))
    return e1, e2, e3


_GROUP15_SYMBOLS = {"N", "P", "AS", "SB", "BI", "MC"}


def _canonical_valence_directions(total_valence: int, symbol: str) -> list[np.ndarray]:
    """Canonical coordination directions for valence-up/down H relayout."""
    n = max(1, int(total_valence))
    sym = symbol.strip().upper()

    if n == 1:
        return [np.array([1.0, 0.0, 0.0], dtype=np.float64)]

    if n == 2:
        # Bent by default as requested for valence 2.
        angle = math.radians(104.5)
        half = angle / 2.0
        return [
            unit_vector(np.array([math.cos(half), math.sin(half), 0.0], dtype=np.float64)),
            unit_vector(np.array([math.cos(half), -math.sin(half), 0.0], dtype=np.float64)),
        ]

    if n == 3:
        if sym in _GROUP15_SYMBOLS:
            # Trigonal pyramidal.
            z = -0.35
            radial = math.sqrt(max(1.0e-12, 1.0 - z * z))
            return [
                unit_vector(np.array([radial * math.cos(phi), radial * math.sin(phi), z], dtype=np.float64))
                for phi in (0.0, 2.0 * math.pi / 3.0, 4.0 * math.pi / 3.0)
            ]
        # Trigonal planar.
        return [
            unit_vector(np.array([math.cos(phi), math.sin(phi), 0.0], dtype=np.float64))
            for phi in (0.0, 2.0 * math.pi / 3.0, 4.0 * math.pi / 3.0)
        ]

    if n == 4:
        return [
            unit_vector(np.array([1.0, 1.0, 1.0], dtype=np.float64)),
            unit_vector(np.array([1.0, -1.0, -1.0], dtype=np.float64)),
            unit_vector(np.array([-1.0, 1.0, -1.0], dtype=np.float64)),
            unit_vector(np.array([-1.0, -1.0, 1.0], dtype=np.float64)),
        ]

    if n == 5:
        # Trigonal bipyramidal: axial first, then equatorial.
        return [
            np.array([0.0, 0.0, 1.0], dtype=np.float64),
            np.array([0.0, 0.0, -1.0], dtype=np.float64),
            np.array([1.0, 0.0, 0.0], dtype=np.float64),
            unit_vector(np.array([math.cos(2.0 * math.pi / 3.0), math.sin(2.0 * math.pi / 3.0), 0.0], dtype=np.float64)),
            unit_vector(np.array([math.cos(4.0 * math.pi / 3.0), math.sin(4.0 * math.pi / 3.0), 0.0], dtype=np.float64)),
        ]

    if n == 6:
        # Octahedral.
        return [
            np.array([1.0, 0.0, 0.0], dtype=np.float64),
            np.array([-1.0, 0.0, 0.0], dtype=np.float64),
            np.array([0.0, 1.0, 0.0], dtype=np.float64),
            np.array([0.0, -1.0, 0.0], dtype=np.float64),
            np.array([0.0, 0.0, 1.0], dtype=np.float64),
            np.array([0.0, 0.0, -1.0], dtype=np.float64),
        ]

    if n == 7:
        # Pentagonal bipyramidal: axial first, then pentagonal plane.
        return [
            np.array([0.0, 0.0, 1.0], dtype=np.float64),
            np.array([0.0, 0.0, -1.0], dtype=np.float64),
            *[
                unit_vector(np.array([math.cos(2.0 * math.pi * i / 5.0), math.sin(2.0 * math.pi * i / 5.0), 0.0], dtype=np.float64))
                for i in range(5)
            ],
        ]

    # Fallback for very high valence: distribute directions around a circle.
    return [
        unit_vector(np.array([math.cos(2.0 * math.pi * i / n), math.sin(2.0 * math.pi * i / n), 0.15 * ((i % 2) * 2 - 1)], dtype=np.float64))
        for i in range(n)
    ]


def _wahba_rotation(source_dirs: list[np.ndarray], target_dirs: list[np.ndarray]) -> np.ndarray:
    if not source_dirs or not target_dirs or len(source_dirs) != len(target_dirs):
        return np.eye(3, dtype=np.float64)
    if len(source_dirs) == 1:
        return _rotation_matrix_from_vectors(source_dirs[0], target_dirs[0])

    source = np.vstack([unit_vector(v) for v in source_dirs])
    target = np.vstack([unit_vector(v) for v in target_dirs])
    h = source.T @ target
    try:
        u, _s, vt = np.linalg.svd(h)
    except Exception:
        return np.eye(3, dtype=np.float64)
    r = vt.T @ u.T
    if np.linalg.det(r) < 0.0:
        vt[-1, :] *= -1.0
        r = vt.T @ u.T
    return r


def _best_geometry_rotation(canonical: list[np.ndarray], heavy_dirs: list[np.ndarray]) -> tuple[np.ndarray, set[int]]:
    """Align canonical geometry to existing non-H neighbor directions."""
    if not heavy_dirs:
        return np.eye(3, dtype=np.float64), set()

    targets = [unit_vector(v) for v in heavy_dirs if float(np.linalg.norm(v)) > 1.0e-10]
    if not targets:
        return np.eye(3, dtype=np.float64), set()

    m = min(len(targets), len(canonical))
    best_score = float("inf")
    best_r = np.eye(3, dtype=np.float64)
    best_used: set[int] = set()

    for indices in itertools.permutations(range(len(canonical)), m):
        sources = [canonical[i] for i in indices]
        r = _wahba_rotation(sources, targets[:m])
        score = 0.0
        for src, tgt in zip(sources, targets[:m]):
            score += float(np.linalg.norm(r @ src - tgt))
        if score < best_score:
            best_score = score
            best_r = r
            best_used = set(indices)

    return best_r, best_used


def _hydrogen_directions(existing_neighbor_dirs: list[np.ndarray], count: int, symbol: str = "C") -> list[np.ndarray]:
    """Generate H directions from total valence geometry.

    The geometry is selected from total_valence = heavy-neighbor count + H count:
    valence 2 -> bent, 3 -> trigonal pyramidal for group 15 otherwise trigonal
    planar, 4 -> tetrahedral, 5 -> trigonal bipyramidal, 6 -> octahedral,
    7 -> pentagonal bipyramidal.
    """
    if count <= 0:
        return []

    heavy = [unit_vector(v) for v in existing_neighbor_dirs if float(np.linalg.norm(v)) > 1.0e-10]
    total_valence = len(heavy) + int(count)
    canonical = _canonical_valence_directions(total_valence, symbol)
    rotation, used = _best_geometry_rotation(canonical, heavy)
    available = [i for i in range(len(canonical)) if i not in used]

    if len(available) < count:
        available.extend([i for i in range(len(canonical)) if i in used])
    directions = [unit_vector(rotation @ canonical[i]) for i in available[:count]]
    return directions



def _block_attached_components(block: BuildingBlock, selected_atom_index: int, drop_atoms: set[int]) -> set[int]:
    """Return block atoms that should be copied into the target molecule."""
    return {i for i in range(len(block.atoms)) if i != selected_atom_index and i not in drop_atoms}


def _block_neighbor_indices(block: BuildingBlock, atom_index: int) -> list[int]:
    out: list[int] = []
    for bond in block.bonds:
        if int(bond.i) == int(atom_index):
            out.append(int(bond.j))
        elif int(bond.j) == int(atom_index):
            out.append(int(bond.i))
    return out


def _block_bond_order_sum(block: BuildingBlock, atom_index: int) -> float:
    total = 0.0
    for bond in block.bonds:
        if int(bond.i) == int(atom_index) or int(bond.j) == int(atom_index):
            total += bond_effective_valence_order(bond.order)
    return total


def _molecule_bond_order_sum(mol: Molecule, atom_index: int) -> float:
    total = 0.0
    for bond in mol.bonds:
        if int(bond.i) == int(atom_index) or int(bond.j) == int(atom_index):
            total += bond_effective_valence_order(bond.order)
    return total



def _single_neighbor_hydrogens(block: BuildingBlock, selected_atom_index: int) -> list[int]:
    """Direct terminal H neighbors of the selected atom."""
    selected_atom_index = int(selected_atom_index)
    neighbor_counts: dict[int, int] = {i: 0 for i in range(len(block.atoms))}
    direct: list[int] = []
    for bond in block.bonds:
        i, j = int(bond.i), int(bond.j)
        if i in neighbor_counts:
            neighbor_counts[i] += 1
        if j in neighbor_counts:
            neighbor_counts[j] += 1
        if i == selected_atom_index:
            direct.append(j)
        elif j == selected_atom_index:
            direct.append(i)
    out: list[int] = []
    for idx in direct:
        if (
            0 <= idx < len(block.atoms)
            and block.atoms[idx].symbol.upper() == "H"
            and neighbor_counts.get(idx, 0) <= 1
        ):
            out.append(idx)
    return out


@dataclass(frozen=True)
class AttachmentHydrogenPlan:
    remove_main_h: set[int]
    drop_block_h: set[int]
    desired_h_count: int
    missing_h_count: int
    protected_valence: float
    template_valence: float


def _main_target_terminal_hydrogens(mol: Molecule, atom_index: int) -> set[int]:
    """Terminal H neighbors attached to the clicked atom.

    The clicked atom itself is never returned.  Therefore replacing terminal H
    in X-H is handled as replacement of that H, not deletion of the target atom.
    """
    out: set[int] = set()
    atom_index = int(atom_index)
    for nb in _bond_neighbors(mol, atom_index):
        if (
            0 <= nb < len(mol.atoms)
            and nb != atom_index
            and mol.atoms[nb].symbol.upper() == "H"
            and len(_bond_neighbors(mol, nb)) <= 1
        ):
            out.add(nb)
    return out


def _protected_main_valence(mol: Molecule, atom_index: int, terminal_h: set[int]) -> float:
    """Bond-order sum from clicked atom to neighbors that should be preserved."""
    total = 0.0
    atom_index = int(atom_index)
    for nb, order in _bond_neighbors_with_order(mol, atom_index):
        if nb in terminal_h:
            continue
        total += bond_effective_valence_order(order)
    return total


def _block_terminal_hydrogens(block: BuildingBlock, selected_atom_index: int) -> list[int]:
    return _single_neighbor_hydrogens(block, selected_atom_index)


def _block_non_terminal_h_valence(block: BuildingBlock, selected_atom_index: int) -> float:
    """Valence around the selected block atom that remains inside the block.

    Terminal H atoms on the selected atom are the replaceable sites used by the
    builder.  All other neighboring atoms are kept as part of the block
    fragment.  Counting this preserved fragment valence makes functional-group
    attachment obey the same H-deletion/valence rule as periodic-table
    geometries: the new main-molecule bond replaces one terminal H from the
    selected atom when such a terminal H exists, instead of adding extra H atoms
    to already saturated groups such as phenyl or nitro fragments.
    """
    selected_atom_index = int(selected_atom_index)
    terminal_h = set(_block_terminal_hydrogens(block, selected_atom_index))
    total = 0.0
    for bond in block.bonds:
        i, j = int(bond.i), int(bond.j)
        if i == selected_atom_index:
            nb = j
        elif j == selected_atom_index:
            nb = i
        else:
            continue
        if nb in terminal_h:
            continue
        total += bond_effective_valence_order(bond.order)
    return total


def _build_attachment_h_plan(
    mol: Molecule,
    atom_index: int,
    block: BuildingBlock,
    selected_atom_index: int,
    preferred_leaving_hydrogen_index: Optional[int] = None,
) -> AttachmentHydrogenPlan:
    """Plan H deletion/addition from both main molecule and block.

    The selected geometry defines the intended valence.  Existing non-terminal-H
    bonds around the clicked atom are preserved.  Existing terminal H atoms on
    the clicked atom are removed and replaced by the number of H atoms required
    after counting both the preserved main-molecule bonds and the preserved
    non-H bonds inside the selected block.

    Examples:
      X-CH2-Y + O(H)2 -> X-O-Y
      X-CH3   + P(H)3 -> X-PH2
      isolated H + C(H)4 -> CH4
      X-H        + C(H)4 -> X-CH3
      X-H        + Ph-H  -> X-Ph

    If the selected block atom is H, the special -H-fragment attachment is
    preserved without automatic H planning.
    """
    selected = block.atoms[int(selected_atom_index)]

    # A one-atom building block is an element replacement, not a fragment
    # attachment.  Keep every existing bond and terminal hydrogen on the main
    # molecule.  The previous generic valence calculation treated a bondless
    # atom template as valence zero and therefore removed all target H atoms.
    if len(block.atoms) == 1 and not block.bonds:
        terminal_h = _main_target_terminal_hydrogens(mol, int(atom_index))
        return AttachmentHydrogenPlan(
            remove_main_h=set(),
            drop_block_h=set(),
            desired_h_count=len(terminal_h),
            missing_h_count=0,
            protected_valence=_protected_main_valence(mol, int(atom_index), terminal_h),
            template_valence=0.0,
        )

    # Replacing an isolated atom does not create an external bond to the
    # building block.  Therefore no block-side hydrogen is a leaving atom,
    # even when the preview has a red H selected as the default attachment
    # site.  Copy the selected connected block exactly as configured.  This
    # keeps CH4 as CH4 when an isolated H atom is replaced, while bonded
    # terminal H replacement (X-H -> X-CH3) continues to consume one block H.
    if mol.atoms[int(atom_index)].symbol.upper() == "H" and not _bond_neighbors(mol, int(atom_index)):
        block_terminal_h = _block_terminal_hydrogens(block, int(selected_atom_index))
        return AttachmentHydrogenPlan(
            remove_main_h=set(),
            drop_block_h=set(),
            desired_h_count=len(block_terminal_h),
            missing_h_count=0,
            protected_valence=0.0,
            template_valence=max(0.0, _block_bond_order_sum(block, int(selected_atom_index))),
        )

    if selected.symbol.upper() == "H":
        return AttachmentHydrogenPlan(
            remove_main_h=set(),
            drop_block_h=set(),
            desired_h_count=0,
            missing_h_count=0,
            protected_valence=0.0,
            template_valence=_block_bond_order_sum(block, int(selected_atom_index)),
        )

    main_terminal_h = _main_target_terminal_hydrogens(mol, int(atom_index))
    protected_valence = _protected_main_valence(mol, int(atom_index), main_terminal_h)
    template_valence = max(0.0, _block_bond_order_sum(block, int(selected_atom_index)))
    preserved_block_valence = _block_non_terminal_h_valence(block, int(selected_atom_index))

    # Periodic-table geometries have only terminal H atoms around the selected
    # atom, so preserved_block_valence is zero and this reduces to the previous
    # rule.  Functional groups may already have C-C, C=O, N=O, aromatic, etc.
    # bonds around the selected atom; those bonds are retained and must be
    # counted before deciding how many selected-atom H atoms should survive.
    desired_h_count = max(0, int(round(template_valence - protected_valence - preserved_block_valence)))

    block_terminal_h = _block_terminal_hydrogens(block, int(selected_atom_index))
    if preferred_leaving_hydrogen_index is None:
        preferred_leaving_hydrogen_index = getattr(block, "leaving_hydrogen_index", None)
    try:
        preferred = int(preferred_leaving_hydrogen_index) if preferred_leaving_hydrogen_index is not None else None
    except (TypeError, ValueError):
        preferred = None
    # A red H selected in the building-block preview is an explicit leaving
    # atom, not merely a tie-breaker for valence cleanup.  Remove it
    # unconditionally and never synthesize a replacement H for the same site.
    # Remaining terminal hydrogens still follow the legacy valence planner.
    forced_drop: set[int] = set()
    available_terminal_h = list(block_terminal_h)
    if preferred in available_terminal_h:
        forced_drop.add(preferred)
        available_terminal_h = [idx for idx in available_terminal_h if idx != preferred]
        desired_h_count = min(desired_h_count, len(available_terminal_h))

    keep_h_count = min(desired_h_count, len(available_terminal_h))
    drop_block_h = forced_drop.union(available_terminal_h[keep_h_count:])
    missing_h_count = max(0, desired_h_count - keep_h_count)

    return AttachmentHydrogenPlan(
        remove_main_h=set(main_terminal_h),
        drop_block_h=drop_block_h,
        desired_h_count=desired_h_count,
        missing_h_count=missing_h_count,
        protected_valence=protected_valence,
        template_valence=template_valence,
    )


def _remove_atoms_preserving_index(mol: Molecule, remove_indices: set[int], keep_index: int) -> int:
    """Remove atoms and return the new index of keep_index."""
    remove_set = {int(idx) for idx in remove_indices if 0 <= int(idx) < len(mol.atoms)}
    keep_index = int(keep_index)
    if keep_index in remove_set:
        raise ValueError("Cannot remove the clicked atom during attachment")

    if not remove_set:
        return keep_index

    old_to_new: dict[int, int] = {}
    new_atoms: list[Atom] = []
    for old_idx, atom in enumerate(mol.atoms):
        if old_idx in remove_set:
            continue
        old_to_new[old_idx] = len(new_atoms)
        new_atoms.append(atom)

    new_bonds: list[Bond] = []
    for bond in mol.bonds:
        if int(bond.i) in remove_set or int(bond.j) in remove_set:
            continue
        if int(bond.i) in old_to_new and int(bond.j) in old_to_new:
            new_bonds.append(Bond(old_to_new[int(bond.i)], old_to_new[int(bond.j)], int(bond.order)))

    mol.atoms = new_atoms
    mol.bonds = new_bonds
    mol.modified = True
    return old_to_new[keep_index]



def _safe_unit(vec: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    out = unit_vector(vec)
    if float(np.linalg.norm(out)) < 1.0e-10:
        return unit_vector(fallback)
    return out


def _rotation_matrix_from_vectors(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    """Return matrix rotating source direction onto target direction."""
    a = _safe_unit(np.asarray(source, dtype=np.float64), np.array([1.0, 0.0, 0.0]))
    b = _safe_unit(np.asarray(target, dtype=np.float64), np.array([1.0, 0.0, 0.0]))
    dot = float(np.clip(np.dot(a, b), -1.0, 1.0))
    if dot > 1.0 - 1.0e-10:
        return np.eye(3, dtype=np.float64)
    if dot < -1.0 + 1.0e-10:
        ref = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        if abs(float(np.dot(a, ref))) > 0.9:
            ref = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        axis = unit_vector(np.cross(a, ref))
        return _axis_angle_matrix(axis, math.pi)

    v = np.cross(a, b)
    s = float(np.linalg.norm(v))
    k = np.array(
        [
            [0.0, -v[2], v[1]],
            [v[2], 0.0, -v[0]],
            [-v[1], v[0], 0.0],
        ],
        dtype=np.float64,
    )
    return np.eye(3, dtype=np.float64) + k + k @ k * ((1.0 - dot) / (s * s))


def _axis_angle_matrix(axis: np.ndarray, angle: float) -> np.ndarray:
    axis = _safe_unit(np.asarray(axis, dtype=np.float64), np.array([1.0, 0.0, 0.0]))
    x, y, z = axis
    c = math.cos(float(angle))
    s = math.sin(float(angle))
    t = 1.0 - c
    return np.array(
        [
            [t * x * x + c, t * x * y - s * z, t * x * z + s * y],
            [t * x * y + s * z, t * y * y + c, t * y * z - s * x],
            [t * x * z - s * y, t * y * z + s * x, t * z * z + c],
        ],
        dtype=np.float64,
    )


def _target_center_for_attachment(mol: Molecule, atom_index: int, selected_symbol: str) -> np.ndarray:
    """Return the replacement atom position for builder attachment.

    Internal replacement, e.g. X-Y-Z with Y clicked, keeps Y fixed so the
    surrounding structure is not moved.

    Terminal replacement, e.g. X-H with H clicked, moves the replacement atom
    along the original terminal bond direction to a covalent-radius based
    natural bond length.  This gives X-C, X-O, X-N... distances that are more
    natural than reusing the original X-H distance.
    """
    atom_index = int(atom_index)
    old_center = np.asarray(mol.atoms[atom_index].pos(), dtype=np.float64)
    neighbors = _bond_neighbors_with_order(mol, atom_index)
    if len(neighbors) != 1:
        return old_center

    nb_idx, order = neighbors[0]
    if nb_idx < 0 or nb_idx >= len(mol.atoms):
        return old_center

    nb_atom = mol.atoms[nb_idx]
    nb_center = np.asarray(nb_atom.pos(), dtype=np.float64)
    direction = old_center - nb_center
    direction = _safe_unit(direction, np.array([1.0, 0.0, 0.0], dtype=np.float64))
    length = _bond_length(selected_symbol, nb_atom.symbol, int(order))
    return nb_center + direction * length



def _main_connection_vectors(mol: Molecule, atom_index: int) -> tuple[np.ndarray, np.ndarray]:
    """Return inward and outward directions around the clicked atom.

    inward:  clicked atom -> existing neighbor centroid
    outward: existing neighbor centroid -> clicked atom
    """
    target = np.asarray(mol.atoms[int(atom_index)].pos(), dtype=np.float64)
    neighbors = _bond_neighbors(mol, int(atom_index))
    if not neighbors:
        inward = np.array([-1.0, 0.0, 0.0], dtype=np.float64)
    else:
        centers = [np.asarray(mol.atoms[i].pos(), dtype=np.float64) for i in neighbors if 0 <= i < len(mol.atoms)]
        if centers:
            centroid = np.mean(np.vstack(centers), axis=0)
            inward = centroid - target
        else:
            inward = np.array([-1.0, 0.0, 0.0], dtype=np.float64)
    inward = _safe_unit(inward, np.array([-1.0, 0.0, 0.0], dtype=np.float64))
    outward = -inward
    return inward, outward


def _block_growth_vector(
    block: BuildingBlock,
    selected_atom_index: int,
    kept_atoms: set[int],
    dropped_atoms: set[int],
) -> tuple[np.ndarray, str]:
    """Direction used to orient the building block before attachment.

    If terminal H atoms are dropped to satisfy valence, the selected->dropped-H
    vector represents the old block bond direction being replaced by the main
    molecule bond.  Otherwise, the block is oriented by the direction from the
    selected atom toward the remaining block fragment.
    """
    selected_center = np.asarray(block.atoms[int(selected_atom_index)].pos(), dtype=np.float64)

    dropped_h = [idx for idx in sorted(dropped_atoms) if 0 <= idx < len(block.atoms)]
    if dropped_h:
        vecs = [np.asarray(block.atoms[idx].pos(), dtype=np.float64) - selected_center for idx in dropped_h]
        return _safe_unit(np.mean(np.vstack(vecs), axis=0), np.array([1.0, 0.0, 0.0])), "dropped"

    candidate_neighbors = [idx for idx in _block_neighbor_indices(block, int(selected_atom_index)) if idx in kept_atoms]
    if candidate_neighbors:
        vecs = [np.asarray(block.atoms[idx].pos(), dtype=np.float64) - selected_center for idx in candidate_neighbors]
        return _safe_unit(np.mean(np.vstack(vecs), axis=0), np.array([1.0, 0.0, 0.0])), "growth"

    if kept_atoms:
        coords = [np.asarray(block.atoms[idx].pos(), dtype=np.float64) for idx in kept_atoms]
        centroid = np.mean(np.vstack(coords), axis=0)
        return _safe_unit(centroid - selected_center, np.array([1.0, 0.0, 0.0])), "growth"

    return np.array([1.0, 0.0, 0.0], dtype=np.float64), "growth"


_VDW_RADIUS = {
    "H": 1.20,
    "B": 1.92,
    "C": 1.70,
    "N": 1.55,
    "O": 1.52,
    "F": 1.47,
    "SI": 2.10,
    "P": 1.80,
    "S": 1.80,
    "CL": 1.75,
    "BR": 1.85,
    "I": 1.98,
}


def _vdw_radius(symbol: str) -> float:
    return _VDW_RADIUS.get(symbol.strip().upper(), 1.70)


def _clash_score(
    appended_positions: list[np.ndarray],
    appended_symbols: list[str],
    existing_positions: list[np.ndarray],
    existing_symbols: list[str],
) -> float:
    if not appended_positions or not existing_positions:
        return 0.0
    score = 0.0
    for p, s in zip(appended_positions, appended_symbols):
        rp = _vdw_radius(s)
        for q, t in zip(existing_positions, existing_symbols):
            d = float(np.linalg.norm(p - q))
            # A soft 0.75 factor avoids over-penalizing bonded-neighbor regions
            # in unoptimized imported structures.
            overlap = 0.75 * (rp + _vdw_radius(t)) - d
            if overlap > 0.0:
                score += overlap * overlap
    return score


def _rotate_about_axis(points: list[np.ndarray], origin: np.ndarray, axis: np.ndarray, angle: float) -> list[np.ndarray]:
    r = _axis_angle_matrix(axis, angle)
    return [origin + r @ (p - origin) for p in points]


def _optimize_axis_rotation(
    base_positions: dict[int, np.ndarray],
    base_symbols: dict[int, str],
    origin: np.ndarray,
    axis: np.ndarray,
    mol: Molecule,
    atom_index: int,
) -> dict[int, np.ndarray]:
    """Rotate appended atoms around the connection axis to reduce clashes."""
    appended_indices = sorted(base_positions)
    if len(appended_indices) < 2:
        return base_positions

    existing_positions = [
        np.asarray(atom.pos(), dtype=np.float64)
        for i, atom in enumerate(mol.atoms)
        if i != int(atom_index)
    ]
    existing_symbols = [
        atom.symbol
        for i, atom in enumerate(mol.atoms)
        if i != int(atom_index)
    ]

    base_list = [base_positions[i] for i in appended_indices]
    symbols = [base_symbols[i] for i in appended_indices]

    best_score = float("inf")
    best_positions = base_list
    for deg in range(0, 360, 30):
        trial = _rotate_about_axis(base_list, origin, axis, math.radians(float(deg)))
        score = _clash_score(trial, symbols, existing_positions, existing_symbols)
        if score < best_score:
            best_score = score
            best_positions = trial

    return {idx: pos for idx, pos in zip(appended_indices, best_positions)}


def apply_building_block_to_atom(
    mol: Molecule,
    atom_index: int,
    block: BuildingBlock,
    selected_atom_index: Optional[int] = None,
    leaving_hydrogen_index: Optional[int] = None,
) -> None:
    """Attach a building block using the builder-selected atom as connection atom.

    H atoms are planned from both sides of the replacement:
    - non-terminal-H bonds already attached to the clicked atom are preserved;
    - terminal H atoms already attached to the clicked atom are removed;
    - non-H bonds already present inside the selected building block are
      preserved and counted as occupied valence;
    - terminal H atoms from the selected building-block atom are kept only up to
      the selected template valence after preserved bonds are counted;
    - if the template needs more H atoms than it provides, new H atoms are added.

    This makes both periodic-table geometries and functional groups follow the
    same replacement rule.  For example X-H + C(H)4 -> X-CH3 and
    X-H + Ph-H -> X-Ph.
    """
    atom_index = int(atom_index)
    if atom_index < 0 or atom_index >= len(mol.atoms):
        raise IndexError(atom_index)

    if selected_atom_index is None:
        selected_atom_index = int(block.central_atom_index)
    selected_atom_index = int(selected_atom_index)
    if selected_atom_index < 0 or selected_atom_index >= len(block.atoms):
        raise IndexError(selected_atom_index)

    selected = block.atoms[selected_atom_index]
    plan = _build_attachment_h_plan(
        mol,
        atom_index,
        block,
        selected_atom_index,
        preferred_leaving_hydrogen_index=leaving_hydrogen_index,
    )

    # Compute the replacement center before removing terminal H atoms from the
    # main molecule.  Terminal replacement X-H -> X-R uses the original X-H
    # direction but a natural covalent-radius based X-R bond length.  Internal
    # replacement X-Y-Z keeps Y fixed.
    target_center = _target_center_for_attachment(mol, atom_index, selected.symbol)

    # Remove terminal H atoms already attached to the clicked atom before
    # copying the block.  The clicked atom itself is preserved and remapped.
    if plan.remove_main_h:
        atom_index = _remove_atoms_preserving_index(mol, plan.remove_main_h, atom_index)

    target = mol.atoms[atom_index]
    selected_center = np.asarray(selected.pos(), dtype=np.float64)

    inward, outward = _main_connection_vectors(mol, atom_index)

    drop_atoms = set(plan.drop_block_h)
    kept_atoms = _block_attached_components(block, selected_atom_index, drop_atoms)

    block_vec, vec_kind = _block_growth_vector(block, selected_atom_index, kept_atoms, drop_atoms)
    target_vec = inward if vec_kind == "dropped" else outward
    rotation = _rotation_matrix_from_vectors(block_vec, target_vec)

    transformed_positions: dict[int, np.ndarray] = {}
    transformed_symbols: dict[int, str] = {}
    for block_idx in sorted(kept_atoms):
        atom = block.atoms[block_idx]
        local = np.asarray(atom.pos(), dtype=np.float64) - selected_center
        p = target_center + rotation @ local
        transformed_positions[block_idx] = p
        transformed_symbols[block_idx] = atom.symbol

    if transformed_positions:
        transformed_positions = _optimize_axis_rotation(
            transformed_positions,
            transformed_symbols,
            target_center,
            target_vec,
            mol,
            atom_index,
        )

    # Replace the clicked atom by the selected block atom while keeping the
    # main-molecule index and preserved bonds.  Internal atoms stay fixed;
    # terminal replacements are shifted to natural covalent-radius bond lengths.
    target.symbol = selected.symbol
    target.charge = selected.charge
    target.x = float(target_center[0])
    target.y = float(target_center[1])
    target.z = float(target_center[2])

    block_to_mol: dict[int, int] = {selected_atom_index: atom_index}
    for block_idx in sorted(kept_atoms):
        atom = block.atoms[block_idx]
        p = transformed_positions[block_idx]
        new_idx = len(mol.atoms)
        mol.atoms.append(Atom(atom.symbol, float(p[0]), float(p[1]), float(p[2]), atom.charge))
        block_to_mol[block_idx] = new_idx

    seen_bonds = {tuple(sorted((int(b.i), int(b.j)))) for b in mol.bonds}
    for bond in block.bonds:
        i, j = int(bond.i), int(bond.j)
        if i in drop_atoms or j in drop_atoms:
            continue
        if i not in block_to_mol or j not in block_to_mol:
            continue
        a, b = block_to_mol[i], block_to_mol[j]
        if a == b:
            continue
        key = tuple(sorted((a, b)))
        if key in seen_bonds:
            continue
        mol.bonds.append(Bond(key[0], key[1], int(bond.order)))
        seen_bonds.add(key)

    if selected.symbol.upper() != "H" and int(plan.missing_h_count) > 0:
        # Existing template H coordinates encode the requested molecular
        # geometry (square planar, square pyramidal, octahedral, etc.).  Do not
        # run the generic valence-based H relayout when the template already
        # supplies all required H atoms: that relayout maps coordination 4 to
        # tetrahedral and coordination 5 to trigonal-bipyramidal, destroying
        # explicit square-planar/square-pyramidal templates.  Newly synthesized
        # H atoms still use the generic layout because no template coordinate
        # exists for them.
        for _ in range(int(plan.missing_h_count)):
            add_hydrogen_to_atom(mol, atom_index)

    from molecule_editor.core.geometry_stats import mark_molecule_geometry_changed

    mark_molecule_geometry_changed(mol)
    mol.modified = True
