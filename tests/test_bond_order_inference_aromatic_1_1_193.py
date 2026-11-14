from __future__ import annotations

import math
from pathlib import Path

from molecule_editor.core.bond_order_inference import (
    BOND_ORDER_INFERENCE_DETAILS_KEY,
    BOND_ORDER_INFERENCE_SUMMARY_KEY,
    apply_auto_bond_order_inference,
    infer_bond_orders,
)
from molecule_editor.core.chem_annotations import get_bond_properties
from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.models import AROMATIC_BOND_ORDER, Atom, Bond, Molecule
from molecule_editor.core.molecule_io import read_xyz_all


def _benzene_like_ring(*, radius: float = 1.397, z_offset: float = 0.0, include_h: bool = False) -> Molecule:
    atoms: list[Atom] = []
    for index in range(6):
        angle = math.tau * index / 6.0
        z = z_offset if index == 3 else 0.0
        atoms.append(Atom("C", radius * math.cos(angle), radius * math.sin(angle), z))
    bonds = [Bond(index, (index + 1) % 6, 1) for index in range(6)]
    if include_h:
        for index in range(6):
            angle = math.tau * index / 6.0
            atoms.append(Atom("H", (radius + 1.08) * math.cos(angle), (radius + 1.08) * math.sin(angle), 0.0))
            bonds.append(Bond(index, 6 + index, 1))
    return Molecule("benzene_like", "", atoms, bonds, source_format="xyz")


def test_planar_six_member_carbon_ring_is_assigned_aromatic_order_1_1_193() -> None:
    mol = _benzene_like_ring(include_h=True)

    report = infer_bond_orders(mol, apply=True)

    assert [bond.order for bond in mol.bonds[:6]] == [AROMATIC_BOND_ORDER] * 6
    assert [bond.order for bond in mol.bonds[6:]] == [1] * 6
    assert report.changed_count == 6
    assert "aromatic_bonds_detected:6" in report.warnings
    summary = mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]
    assert summary["changed_count"] == 6
    assert "aromatic_bonds_detected:6" in summary["warnings"]
    assert mol.metadata[BOND_ORDER_INFERENCE_DETAILS_KEY][0]["assigned_order"] == AROMATIC_BOND_ORDER
    assert get_bond_properties(mol, 0).aromatic is True
    assert mol.metadata["aromatic_display_mode"] == "aromatic"


def test_aromatic_assignment_is_reported_without_mutating_when_apply_false_1_1_193() -> None:
    mol = _benzene_like_ring()

    report = infer_bond_orders(mol, apply=False)

    assert report.changed_count == 6
    assert [bond.order for bond in mol.bonds] == [1] * 6
    assert BOND_ORDER_INFERENCE_SUMMARY_KEY not in mol.metadata


def test_nonplanar_six_member_ring_still_uses_distance_only_aromatic_rule_1_1_193() -> None:
    mol = _benzene_like_ring(z_offset=0.35)

    report = infer_bond_orders(mol, apply=True)

    assert [bond.order for bond in mol.bonds] == [AROMATIC_BOND_ORDER] * 6
    assert "aromatic_bonds_detected:6" in report.warnings
    assert report.changed_count == 6


def test_cyclohexane_length_ring_is_not_marked_aromatic_1_1_193() -> None:
    # A regular six-member carbon ring with single-bond-like side length around 1.54 A.
    mol = _benzene_like_ring(radius=1.54)

    report = infer_bond_orders(mol, apply=True)

    assert [bond.order for bond in mol.bonds] == [1] * 6
    assert report.changed_count == 0


def test_explicit_orders_are_not_overwritten_by_aromatic_perception_1_1_193() -> None:
    mol = _benzene_like_ring()
    mol.bonds[0].order = 2
    mol.metadata["explicit_bond_orders"] = True

    report = apply_auto_bond_order_inference(mol, mode="conservative")

    assert report is None
    assert [bond.order for bond in mol.bonds] == [2, 1, 1, 1, 1, 1]


def test_xyz_benzene_without_bond_orders_gets_aromatic_bonds_on_load_1_1_193(tmp_path: Path) -> None:
    path = tmp_path / "benzene_minimal.xyz"
    lines = ["6", "benzene ring without bond records"]
    for index in range(6):
        angle = math.tau * index / 6.0
        lines.append(f"C {1.397 * math.cos(angle):.6f} {1.397 * math.sin(angle):.6f} 0.000000")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    mol = read_xyz_all(str(path))[0]

    assert len(mol.bonds) == 6
    assert {bond.order for bond in mol.bonds} == {AROMATIC_BOND_ORDER}
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["changed_count"] == 6


def test_auto_bond_order_inference_off_keeps_benzene_single_on_load_1_1_193(tmp_path: Path) -> None:
    path = tmp_path / "benzene_minimal.xyz"
    lines = ["6", "benzene ring without bond records"]
    for index in range(6):
        angle = math.tau * index / 6.0
        lines.append(f"C {1.397 * math.cos(angle):.6f} {1.397 * math.sin(angle):.6f} 0.000000")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    mol = read_xyz_all(str(path), DocumentLoadOptions(auto_bond_order_inference="off"))[0]

    assert len(mol.bonds) == 6
    assert {bond.order for bond in mol.bonds} == {1}
    assert BOND_ORDER_INFERENCE_SUMMARY_KEY not in mol.metadata
