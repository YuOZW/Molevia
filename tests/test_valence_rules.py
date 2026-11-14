from molecule_editor.core.chem_annotations import set_formal_charge
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.valence_rules import (
    atom_degree,
    available_valence,
    bond_order_sum,
    choose_terminal_hydrogen_for_replacement,
    hydrogens_needed,
    standard_valence,
    terminal_hydrogen_indices,
    valence_rule_for_symbol,
)


def _methane() -> Molecule:
    return Molecule(
        "methane",
        "",
        [
            Atom("C", 0, 0, 0),
            Atom("H", 1, 0, 0),
            Atom("H", -1, 0, 0),
            Atom("H", 0, 1, 0),
            Atom("H", 0, -1, 0),
        ],
        [Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)],
    )


def test_standard_valence_handles_common_charged_cases() -> None:
    assert standard_valence("C") == 4
    assert standard_valence("N", formal_charge=1) == 4
    assert standard_valence("O", formal_charge=-1) == 1
    assert valence_rule_for_symbol("Fe").default_valence == 0


def test_bond_order_sum_and_terminal_hydrogens() -> None:
    mol = _methane()

    assert bond_order_sum(mol, 0) == 4.0
    assert atom_degree(mol, 0) == 4
    assert terminal_hydrogen_indices(mol, 0) == [1, 2, 3, 4]
    assert choose_terminal_hydrogen_for_replacement(mol, 0) == 1
    assert hydrogens_needed(mol, 0) == 0


def test_available_valence_uses_annotation_formal_charge() -> None:
    mol = Molecule("ammonium", "", [Atom("N", 0, 0, 0), Atom("H", 1, 0, 0), Atom("H", 0, 1, 0), Atom("H", 0, 0, 1)], [Bond(0, 1), Bond(0, 2), Bond(0, 3)])
    set_formal_charge(mol, 0, 1)

    assert available_valence(mol, 0) == 1.0
