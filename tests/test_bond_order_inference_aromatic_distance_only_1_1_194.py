from __future__ import annotations

from molecule_editor.core.bond_order_inference import BOND_ORDER_INFERENCE_SUMMARY_KEY, infer_bond_orders
from molecule_editor.core.chem_annotations import get_bond_properties
from molecule_editor.core.models import AROMATIC_BOND_ORDER, Atom, Bond, Molecule


def test_acyclic_aromatic_distance_bond_is_marked_without_ring_requirement_1_1_194() -> None:
    mol = Molecule(
        "acyclic_c_c_resonance_distance",
        "",
        [Atom("C", 0.0, 0.0, 0.0), Atom("C", 1.39, 0.0, 0.0)],
        [Bond(0, 1, 1)],
        source_format="xyz",
    )

    report = infer_bond_orders(mol, apply=True)

    assert mol.bonds[0].order == AROMATIC_BOND_ORDER
    assert report.changed_count == 1
    assert "aromatic_bonds_detected:1" in report.warnings
    assert get_bond_properties(mol, 0).aromatic is True
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["changed_count"] == 1


def test_aromatic_distance_rule_is_not_limited_to_carbon_nitrogen_pairs_1_1_194() -> None:
    mol = Molecule(
        "c_o_resonance_distance",
        "",
        [Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.33, 0.0, 0.0)],
        [Bond(0, 1, 1)],
        source_format="xyz",
    )

    report = infer_bond_orders(mol, apply=True)

    assert mol.bonds[0].order == AROMATIC_BOND_ORDER
    assert report.changed_count == 1
    assert "aromatic_bonds_detected:1" in report.warnings


def test_aromatic_distance_rule_still_uses_valence_constraints_1_1_194() -> None:
    mol = Molecule(
        "overfull_carbon_resonance_distances",
        "",
        [
            Atom("C", 0.0, 0.0, 0.0),
            Atom("C", 1.39, 0.0, 0.0),
            Atom("C", -1.39, 0.0, 0.0),
            Atom("C", 0.0, 1.39, 0.0),
        ],
        [Bond(0, 1, 1), Bond(0, 2, 1), Bond(0, 3, 1)],
        source_format="xyz",
    )

    report = infer_bond_orders(mol, apply=True)

    assert sum(1 for bond in mol.bonds if bond.order == AROMATIC_BOND_ORDER) == 2
    assert any(warning.startswith("valence_constraints_demoted:") for warning in report.warnings)


def test_single_and_double_endpoint_distances_are_not_marked_aromatic_1_1_194() -> None:
    single_like = Molecule("single", "", [Atom("C", 0, 0, 0), Atom("C", 1.54, 0, 0)], [Bond(0, 1, 1)])
    double_like = Molecule("double", "", [Atom("C", 0, 0, 0), Atom("C", 1.34, 0, 0)], [Bond(0, 1, 1)])

    single_report = infer_bond_orders(single_like, apply=True)
    double_report = infer_bond_orders(double_like, apply=True)

    assert single_like.bonds[0].order == 1
    assert double_like.bonds[0].order == 2
    assert "aromatic_bonds_detected:1" not in single_report.warnings
    assert "aromatic_bonds_detected:1" not in double_report.warnings
