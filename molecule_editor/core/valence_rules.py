from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from molecule_editor.core.chem_annotations import get_atom_properties
from molecule_editor.core.models import AROMATIC_BOND_ORDER, Molecule, bond_effective_valence_order, normalize_bond_order


@dataclass(frozen=True)
class ValenceRule:
    symbol: str
    default_valence: int
    allowed_valences: tuple[int, ...]
    notes: str = ""


# Conservative main-group defaults for editor H-planning.  These are not a
# valence theorem; unusual compounds should keep explicit hydrogens/charges.
_VALENCE_RULES: dict[str, ValenceRule] = {
    "H": ValenceRule("H", 1, (1,)),
    "B": ValenceRule("B", 3, (3, 4)),
    "C": ValenceRule("C", 4, (4,)),
    "N": ValenceRule("N", 3, (3, 4)),
    "O": ValenceRule("O", 2, (1, 2, 3)),
    "F": ValenceRule("F", 1, (1,)),
    "Si": ValenceRule("Si", 4, (4,)),
    "P": ValenceRule("P", 3, (3, 5)),
    "S": ValenceRule("S", 2, (2, 4, 6)),
    "Cl": ValenceRule("Cl", 1, (1,)),
    "Br": ValenceRule("Br", 1, (1,)),
    "I": ValenceRule("I", 1, (1,)),
}
_TRANSITION_METALS = {
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd",
    "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
}


def valence_rule_for_symbol(symbol: str) -> ValenceRule:
    normalized = str(symbol or "").strip()
    if normalized in _VALENCE_RULES:
        return _VALENCE_RULES[normalized]
    if normalized in _TRANSITION_METALS:
        return ValenceRule(normalized, 0, (), "transition-metal valence is context dependent")
    return ValenceRule(normalized, 0, (), "no standard editor valence rule")


def standard_valence(symbol: str, formal_charge: int = 0) -> int:
    """Return a conservative target valence for hydrogen planning."""

    rule = valence_rule_for_symbol(symbol)
    if symbol == "N" and int(formal_charge) > 0:
        return 4
    if symbol == "O" and int(formal_charge) < 0:
        return 1
    if symbol == "B" and int(formal_charge) < 0:
        return 4
    return int(rule.default_valence)


def bond_order_sum(mol: Molecule, atom_index: int, *, include_weak: bool = False) -> float:
    atom_index = int(atom_index)
    total = 0.0
    bond_props = mol.metadata.get("bond_properties", []) if isinstance(mol.metadata, dict) else []
    for bond_index, bond in enumerate(mol.bonds):
        if int(bond.i) != atom_index and int(bond.j) != atom_index:
            continue
        props = bond_props[bond_index] if bond_index < len(bond_props) and isinstance(bond_props[bond_index], dict) else {}
        if props.get("weak") and not include_weak:
            continue
        if props.get("dative"):
            total += 1.0
        else:
            total += bond_effective_valence_order(bond.order)
    return total


def terminal_hydrogen_indices(mol: Molecule, atom_index: int) -> list[int]:
    atom_index = int(atom_index)
    result: list[int] = []
    for bond in mol.bonds:
        if int(bond.i) == atom_index:
            other = int(bond.j)
        elif int(bond.j) == atom_index:
            other = int(bond.i)
        else:
            continue
        if 0 <= other < len(mol.atoms) and mol.atoms[other].symbol.upper() == "H" and atom_degree(mol, other) == 1:
            result.append(other)
    return sorted(set(result))


def atom_degree(mol: Molecule, atom_index: int) -> int:
    atom_index = int(atom_index)
    return sum(1 for b in mol.bonds if int(b.i) == atom_index or int(b.j) == atom_index)


def available_valence(mol: Molecule, atom_index: int) -> float:
    atom = mol.atoms[int(atom_index)]
    props = get_atom_properties(mol, int(atom_index))
    target = standard_valence(atom.symbol, props.formal_charge)
    if target <= 0:
        return 0.0
    return max(0.0, float(target) - bond_order_sum(mol, int(atom_index)))


def hydrogens_needed(mol: Molecule, atom_index: int) -> int:
    return int(round(available_valence(mol, atom_index)))


def choose_terminal_hydrogen_for_replacement(mol: Molecule, atom_index: int) -> int | None:
    hs = terminal_hydrogen_indices(mol, atom_index)
    return hs[0] if hs else None


def compatible_bond_order(symbol_a: str, symbol_b: str, requested_order: int = 1) -> int:
    order = normalize_bond_order(requested_order)
    if symbol_a.upper() == "H" or symbol_b.upper() == "H":
        return 1
    return order
