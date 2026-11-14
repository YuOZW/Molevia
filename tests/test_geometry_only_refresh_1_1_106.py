from __future__ import annotations

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.rendering.geometry_update import (
    geometry_only_refresh_decision,
    geometry_refresh_signature,
    normalized_bond_signature,
)


def _mol(order: int = 1) -> Molecule:
    return Molecule(
        name="ethane",
        path="",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("C", 1.5, 0.0, 0.0)],
        bonds=[Bond(0, 1, order)],
    )


def _sig(mol: Molecule, **kwargs):
    defaults = dict(
        display_mode="Ball-and-stick",
        color_mode="Default",
        style_mode="Default",
        bond_order_display_mode="Explicit",
        atom_label_mode="none",
        outline_emphasis_enabled=False,
        crystal_ellipsoid_visible=False,
        force_arrows_visible=False,
        dipole_arrow_visible=False,
    )
    defaults.update(kwargs)
    return geometry_refresh_signature(mol, **defaults)


def test_geometry_signature_ignores_coordinate_changes_but_tracks_topology() -> None:
    mol = _mol()
    before = _sig(mol)
    mol.atoms[1].set_pos((2.0, 0.0, 0.0))
    after_move = _sig(mol)
    assert before == after_move

    mol.bonds[0].order = 2
    after_order = _sig(mol)
    assert after_order != before


def test_geometry_only_decision_allows_plain_coordinate_update() -> None:
    mol = _mol()
    before = _sig(mol)
    mol.atoms[0].set_pos((0.1, 0.2, 0.0))
    after = _sig(mol)
    decision = geometry_only_refresh_decision(before, after)
    assert decision.allowed is True
    assert decision.reason == "ok"


def test_geometry_only_decision_rejects_outline_crystal_cube_and_aromatic_explicit() -> None:
    mol = _mol()
    assert geometry_only_refresh_decision(_sig(mol), _sig(mol, outline_emphasis_enabled=True)).allowed is False

    crystal = _mol()
    crystal.metadata["crystal_view"] = True
    sig = _sig(crystal)
    decision = geometry_only_refresh_decision(sig, sig)
    assert decision.allowed is False
    assert decision.reason == "crystal_view"

    aromatic = _mol(order=4)
    sig_arom = _sig(aromatic, bond_order_display_mode="Explicit")
    decision_arom = geometry_only_refresh_decision(sig_arom, sig_arom)
    assert decision_arom.allowed is False
    assert decision_arom.reason == "aromatic_explicit_bonds"

    sig_single = _sig(aromatic, bond_order_display_mode="Single")
    assert geometry_only_refresh_decision(sig_single, sig_single).allowed is True


def test_normalized_bond_signature_is_sorted_and_validated() -> None:
    mol = Molecule(
        name="bad",
        path="",
        atoms=[Atom("C", 0, 0, 0), Atom("O", 1, 0, 0), Atom("H", 2, 0, 0)],
        bonds=[Bond(2, 0, 1), Bond(1, 0, 2)],
    )
    assert normalized_bond_signature(mol) == ((0, 1, 2), (0, 2, 1))
