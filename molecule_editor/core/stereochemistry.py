from __future__ import annotations

"""Stereochemistry, aromaticity, and valence interpretation helpers.

The helpers in this module are intentionally conservative.  They provide the
GUI with stable marker data and metadata annotations without requiring RDKit at
runtime.  When RDKit is available, file readers/writers may provide more exact
stereochemical labels, but the editor can still mark common tetrahedral centers,
E/Z double bonds, aromatic rings, and abnormal organic valence states here.
"""

from dataclasses import dataclass
from enum import Enum
import math
from typing import Iterable, Sequence

from molecule_editor.core.chem_annotations import (
    get_atom_properties,
    get_bond_properties,
    set_atom_properties,
    set_bond_properties,
)
from molecule_editor.core.models import AROMATIC_BOND_ORDER, Bond, Molecule, bond_effective_valence_order
from molecule_editor.core.molecule_io import SYMBOL_TO_ATOMIC_NUMBER
from molecule_editor.core.valence_rules import valence_rule_for_symbol


class AromaticDisplayMode(str, Enum):
    AROMATIC = "aromatic"
    KEKULE = "kekule"


@dataclass(frozen=True)
class ChiralCenterMarker:
    atom_index: int
    label: str
    neighbor_indices: tuple[int, int, int, int]
    priority_order: tuple[int, int, int, int]


@dataclass(frozen=True)
class EZBondMarker:
    bond_index: int
    atom_i: int
    atom_j: int
    label: str
    substituent_i: int
    substituent_j: int


@dataclass(frozen=True)
class AromaticPerceptionResult:
    aromatic_atom_indices: tuple[int, ...]
    aromatic_bond_indices: tuple[int, ...]
    ring_atom_indices: tuple[tuple[int, ...], ...]


@dataclass(frozen=True)
class ValenceMarker:
    atom_index: int
    symbol: str
    valence: float
    allowed_max: float
    message: str


_METALS = {
    "Li", "Be", "Na", "Mg", "Al", "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Ga", "Rb", "Sr", "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Cs", "Ba",
    "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu", "Hf", "Ta",
    "W", "Re", "Os", "Ir", "Pt", "Au", "Hg", "Tl", "Pb", "Bi", "Fr", "Ra", "Ac", "Th", "Pa", "U", "Np", "Pu",
}
_AROMATIC_CAPABLE = {"B", "C", "N", "O", "P", "S", "Se", "As"}


def _atom_number(symbol: str) -> int:
    return int(SYMBOL_TO_ATOMIC_NUMBER.get(str(symbol or ""), 0))


def _neighbors(mol: Molecule) -> list[list[tuple[int, int]]]:
    result: list[list[tuple[int, int]]] = [[] for _ in mol.atoms]
    for bond_index, bond in enumerate(mol.bonds):
        i, j = int(bond.i), int(bond.j)
        if 0 <= i < len(result) and 0 <= j < len(result) and i != j:
            result[i].append((j, bond_index))
            result[j].append((i, bond_index))
    return result


def _bond_index_map(mol: Molecule) -> dict[tuple[int, int], int]:
    mapping: dict[tuple[int, int], int] = {}
    for idx, bond in enumerate(mol.bonds):
        a, b = sorted((int(bond.i), int(bond.j)))
        mapping[(a, b)] = idx
    return mapping


def _substituent_signature(mol: Molecule, atom_index: int, parent: int, depth: int = 2) -> tuple:
    """Small deterministic substituent signature used to avoid false chirality."""

    atom = mol.atoms[int(atom_index)]
    if depth <= 0:
        return (_atom_number(atom.symbol), atom.symbol)
    child_numbers: list[tuple] = []
    for bond in mol.bonds:
        if int(bond.i) == atom_index:
            other = int(bond.j)
        elif int(bond.j) == atom_index:
            other = int(bond.i)
        else:
            continue
        if other == parent:
            continue
        child_numbers.append(_substituent_signature(mol, other, atom_index, depth - 1))
    return (_atom_number(atom.symbol), atom.symbol, tuple(sorted(child_numbers, reverse=True)))


def _vec(mol: Molecule, atom_index: int, origin: int) -> tuple[float, float, float]:
    a = mol.atoms[int(atom_index)]
    o = mol.atoms[int(origin)]
    return (float(a.x) - float(o.x), float(a.y) - float(o.y), float(a.z) - float(o.z))


def _cross(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    return (
        float(a[1]) * float(b[2]) - float(a[2]) * float(b[1]),
        float(a[2]) * float(b[0]) - float(a[0]) * float(b[2]),
        float(a[0]) * float(b[1]) - float(a[1]) * float(b[0]),
    )


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def _det3(a: Sequence[float], b: Sequence[float], c: Sequence[float]) -> float:
    return _dot(a, _cross(b, c))


def detect_chiral_centers(mol: Molecule) -> list[ChiralCenterMarker]:
    """Detect common tetrahedral centers and assign a stable R/S-like marker.

    This is not a full CIP implementation.  It is a conservative editor marker:
    four single-bonded, distinguishable substituents around a non-metal atom are
    labeled using atomic-number priority and handedness of the 3D coordinates.
    """

    neigh = _neighbors(mol)
    markers: list[ChiralCenterMarker] = []
    for atom_index, atom in enumerate(mol.atoms):
        if atom.symbol in _METALS:
            continue
        bonded = neigh[atom_index]
        if len(bonded) != 4:
            continue
        if any(normalize_order_for_stereo(mol.bonds[bond_index].order) != 1 for _, bond_index in bonded):
            continue
        signatures = [_substituent_signature(mol, other, atom_index) for other, _ in bonded]
        if len(set(signatures)) != 4:
            continue
        priority = tuple(
            other for other, _ in sorted(
                bonded,
                key=lambda item: (_substituent_signature(mol, item[0], atom_index), item[0]),
                reverse=True,
            )
        )
        v1 = _vec(mol, priority[0], atom_index)
        v2 = _vec(mol, priority[1], atom_index)
        v3 = _vec(mol, priority[2], atom_index)
        det = _det3(v1, v2, v3)
        if abs(det) < 1.0e-8:
            continue
        label = "R" if det > 0 else "S"
        markers.append(ChiralCenterMarker(atom_index, label, tuple(other for other, _ in bonded), priority))
    return markers


def normalize_order_for_stereo(order: int | float | str) -> int:
    try:
        return int(round(float(order)))
    except Exception:
        return 1


def _highest_priority_substituent(mol: Molecule, center: int, excluded: int) -> int | None:
    candidates: list[int] = []
    for bond in mol.bonds:
        if int(bond.i) == center:
            other = int(bond.j)
        elif int(bond.j) == center:
            other = int(bond.i)
        else:
            continue
        if other != excluded:
            candidates.append(other)
    if not candidates:
        return None
    return max(candidates, key=lambda idx: (_substituent_signature(mol, idx, center), idx))


def detect_ez_bonds(mol: Molecule) -> list[EZBondMarker]:
    markers: list[EZBondMarker] = []
    for bond_index, bond in enumerate(mol.bonds):
        if normalize_order_for_stereo(bond.order) != 2:
            continue
        i, j = int(bond.i), int(bond.j)
        sub_i = _highest_priority_substituent(mol, i, j)
        sub_j = _highest_priority_substituent(mol, j, i)
        if sub_i is None or sub_j is None:
            continue
        axis = _vec(mol, j, i)
        vi = _vec(mol, sub_i, i)
        vj = _vec(mol, sub_j, j)
        ni = _cross(axis, vi)
        nj = _cross(axis, vj)
        norm_product = math.sqrt(max(_dot(ni, ni), 0.0) * max(_dot(nj, nj), 0.0))
        if norm_product < 1.0e-10:
            continue
        label = "E" if _dot(ni, nj) < 0.0 else "Z"
        markers.append(EZBondMarker(bond_index, i, j, label, sub_i, sub_j))
    return markers


def _canonical_cycle(cycle: Sequence[int]) -> tuple[int, ...]:
    values = list(cycle)
    rotations: list[tuple[int, ...]] = []
    for seq in (values, list(reversed(values))):
        for i in range(len(seq)):
            rotations.append(tuple(seq[i:] + seq[:i]))
    return min(rotations)


def _simple_cycles(mol: Molecule, *, min_len: int = 5, max_len: int = 8) -> list[tuple[int, ...]]:
    neigh = [[other for other, _ in items] for items in _neighbors(mol)]
    cycles: set[tuple[int, ...]] = set()

    def dfs(start: int, current: int, path: list[int]) -> None:
        if len(path) > max_len:
            return
        for other in neigh[current]:
            if other == start and len(path) >= min_len:
                cycles.add(_canonical_cycle(path))
            elif other > start and other not in path:
                dfs(start, other, path + [other])

    for start in range(len(mol.atoms)):
        dfs(start, start, [start])
    return sorted(cycles, key=lambda c: (len(c), c))


def _cycle_bond_indices(cycle: Sequence[int], bond_map: dict[tuple[int, int], int]) -> tuple[int, ...] | None:
    indices: list[int] = []
    for pos, atom_index in enumerate(cycle):
        other = cycle[(pos + 1) % len(cycle)]
        key = tuple(sorted((int(atom_index), int(other))))
        if key not in bond_map:
            return None
        indices.append(bond_map[key])
    return tuple(indices)


def _is_aromatic_candidate_ring(mol: Molecule, cycle: Sequence[int], bond_indices: Sequence[int]) -> bool:
    if not all(mol.atoms[i].symbol in _AROMATIC_CAPABLE for i in cycle):
        return False
    orders = [normalize_order_for_stereo(mol.bonds[i].order) for i in bond_indices]
    if not all(order in (1, 2, AROMATIC_BOND_ORDER) for order in orders):
        return False
    if all(order == AROMATIC_BOND_ORDER for order in orders):
        return True
    double_like = sum(1 for order in orders if order in (2, AROMATIC_BOND_ORDER))
    # Common five/six member heteroaromatics and benzene-like alternating rings.
    return double_like >= max(2, len(cycle) // 2)


def perceive_aromatic_bonds(mol: Molecule, *, apply: bool = False) -> AromaticPerceptionResult:
    bond_map = _bond_index_map(mol)
    aromatic_atoms: set[int] = set()
    aromatic_bonds: set[int] = set()
    aromatic_rings: list[tuple[int, ...]] = []
    for cycle in _simple_cycles(mol):
        bond_indices = _cycle_bond_indices(cycle, bond_map)
        if bond_indices is None:
            continue
        if _is_aromatic_candidate_ring(mol, cycle, bond_indices):
            aromatic_atoms.update(int(i) for i in cycle)
            aromatic_bonds.update(int(i) for i in bond_indices)
            aromatic_rings.append(tuple(int(i) for i in cycle))
    if apply:
        for atom_index in aromatic_atoms:
            props = get_atom_properties(mol, atom_index)
            props.aromatic = True
            set_atom_properties(mol, atom_index, props)
        for bond_index in aromatic_bonds:
            props = get_bond_properties(mol, bond_index)
            props.aromatic = True
            props.order_label = "aromatic"
            set_bond_properties(mol, bond_index, props)
            mol.bonds[bond_index].order = AROMATIC_BOND_ORDER
        if aromatic_atoms or aromatic_bonds:
            mol.metadata["aromatic_display_mode"] = AromaticDisplayMode.AROMATIC.value
            mol.modified = True
    return AromaticPerceptionResult(tuple(sorted(aromatic_atoms)), tuple(sorted(aromatic_bonds)), tuple(aromatic_rings))


def _aromatic_bond_indices_from_metadata(mol: Molecule) -> list[int]:
    result: list[int] = []
    for index, bond in enumerate(mol.bonds):
        props = get_bond_properties(mol, index)
        if props.aromatic or normalize_order_for_stereo(bond.order) == AROMATIC_BOND_ORDER:
            result.append(index)
    return result


def kekulize_aromatic_display(mol: Molecule) -> None:
    """Show aromatic bonds as alternating single/double bonds while retaining metadata."""

    perceive_aromatic_bonds(mol, apply=True)
    bond_map = _bond_index_map(mol)
    assigned: set[int] = set()
    for cycle in _simple_cycles(mol):
        bond_indices = _cycle_bond_indices(cycle, bond_map)
        if not bond_indices:
            continue
        if not all(get_bond_properties(mol, b).aromatic or mol.bonds[b].order == AROMATIC_BOND_ORDER for b in bond_indices):
            continue
        for pos, bond_index in enumerate(bond_indices):
            mol.bonds[bond_index].order = 2 if pos % 2 == 0 else 1
            assigned.add(bond_index)
    for pos, bond_index in enumerate(i for i in _aromatic_bond_indices_from_metadata(mol) if i not in assigned):
        mol.bonds[bond_index].order = 2 if pos % 2 == 0 else 1
    mol.metadata["aromatic_display_mode"] = AromaticDisplayMode.KEKULE.value
    mol.modified = True


def restore_aromatic_display(mol: Molecule) -> None:
    for bond_index in _aromatic_bond_indices_from_metadata(mol):
        mol.bonds[bond_index].order = AROMATIC_BOND_ORDER
        props = get_bond_properties(mol, bond_index)
        props.aromatic = True
        props.order_label = "aromatic"
        set_bond_properties(mol, bond_index, props)
    for atom_index in range(len(mol.atoms)):
        if any(
            bond_index in _aromatic_bond_indices_from_metadata(mol)
            and (int(mol.bonds[bond_index].i) == atom_index or int(mol.bonds[bond_index].j) == atom_index)
            for bond_index in range(len(mol.bonds))
        ):
            props = get_atom_properties(mol, atom_index)
            props.aromatic = True
            set_atom_properties(mol, atom_index, props)
    mol.metadata["aromatic_display_mode"] = AromaticDisplayMode.AROMATIC.value
    mol.modified = True


def _is_metal_environment(mol: Molecule, atom_index: int) -> bool:
    atom = mol.atoms[int(atom_index)]
    if atom.symbol in _METALS:
        return True
    for bond in mol.bonds:
        if int(bond.i) == atom_index:
            other = int(bond.j)
        elif int(bond.j) == atom_index:
            other = int(bond.i)
        else:
            continue
        if 0 <= other < len(mol.atoms) and mol.atoms[other].symbol in _METALS:
            return True
    return False


def _effective_valence_for_marker(mol: Molecule, atom_index: int) -> float:
    total = 0.0
    for bond_index, bond in enumerate(mol.bonds):
        if int(bond.i) != atom_index and int(bond.j) != atom_index:
            continue
        props = get_bond_properties(mol, bond_index)
        if props.weak:
            continue
        if props.dative:
            total += 1.0
        else:
            total += bond_effective_valence_order(bond.order)
    return total


def detect_abnormal_valence_markers(mol: Molecule) -> list[ValenceMarker]:
    markers: list[ValenceMarker] = []
    for atom_index, atom in enumerate(mol.atoms):
        if _is_metal_environment(mol, atom_index):
            continue
        rule = valence_rule_for_symbol(atom.symbol)
        if not rule.allowed_valences:
            continue
        max_allowed = float(max(rule.allowed_valences))
        total = _effective_valence_for_marker(mol, atom_index)
        if total > max_allowed + 1.0e-6:
            markers.append(
                ValenceMarker(
                    atom_index=atom_index,
                    symbol=atom.symbol,
                    valence=total,
                    allowed_max=max_allowed,
                    message=f"atom {atom_index + 1} {atom.symbol} valence {total:g} exceeds allowed maximum {max_allowed:g}",
                )
            )
    return markers


def annotate_stereochemistry_and_aromaticity(mol: Molecule) -> dict[str, tuple]:
    """Refresh stereo/aromatic/valence annotations and return marker summary."""

    aromatic = perceive_aromatic_bonds(mol, apply=True)
    chiral = detect_chiral_centers(mol)
    for center in chiral:
        props = get_atom_properties(mol, center.atom_index)
        props.chirality = center.label
        props.stereo_label = center.label
        set_atom_properties(mol, center.atom_index, props)
    ez = detect_ez_bonds(mol)
    for marker in ez:
        props = get_bond_properties(mol, marker.bond_index)
        props.stereo = marker.label
        set_bond_properties(mol, marker.bond_index, props)
    valence = detect_abnormal_valence_markers(mol)
    mol.metadata["stereochemistry_markers"] = {
        "chiral_centers": [center.__dict__ for center in chiral],
        "ez_bonds": [marker.__dict__ for marker in ez],
        "aromatic_bonds": list(aromatic.aromatic_bond_indices),
        "abnormal_valence": [marker.__dict__ for marker in valence],
    }
    mol.modified = True
    return {
        "chiral_centers": tuple(chiral),
        "ez_bonds": tuple(ez),
        "aromatic": (aromatic,),
        "abnormal_valence": tuple(valence),
    }
