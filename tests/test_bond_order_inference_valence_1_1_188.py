from __future__ import annotations

from molecule_editor.core.bond_order_inference import (
    BOND_ORDER_INFERENCE_DETAILS_KEY,
    BOND_ORDER_INFERENCE_SUMMARY_KEY,
    infer_bond_orders,
)
from molecule_editor.core.models import Atom, Bond, Molecule


def test_valence_constraint_demotes_overfilled_carbonyl_candidate() -> None:
    mol = Molecule(
        name="methanol_like_short_co",
        path="",
        atoms=[
            Atom("C", 0.0, 0.0, 0.0),
            Atom("O", 1.22, 0.0, 0.0),
            Atom("H", -1.08, 0.0, 0.0),
            Atom("H", 0.0, 1.08, 0.0),
            Atom("H", 0.0, 0.0, 1.08),
        ],
        bonds=[Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)],
    )

    report = infer_bond_orders(mol, apply=True)

    assert mol.bonds[0].order == 1
    assert report.changed_count == 0
    assert report.ambiguous_count == 1
    assert report.candidates[0].valence_adjusted is True
    assert "valence_demoted" in report.candidates[0].reason
    summary = mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]
    assert summary["valence_adjusted_count"] == 1
    assert "valence_constraints_demoted:1" in summary["warnings"]
    assert mol.metadata[BOND_ORDER_INFERENCE_DETAILS_KEY][0]["valence_adjusted"] is True


def test_valence_constraint_keeps_valid_formaldehyde_carbonyl() -> None:
    mol = Molecule(
        name="formaldehyde",
        path="",
        atoms=[
            Atom("C", 0.0, 0.0, 0.0),
            Atom("O", 1.22, 0.0, 0.0),
            Atom("H", -1.08, 0.0, 0.0),
            Atom("H", 0.0, 1.08, 0.0),
        ],
        bonds=[Bond(0, 1), Bond(0, 2), Bond(0, 3)],
    )

    report = infer_bond_orders(mol, apply=True)

    assert mol.bonds[0].order == 2
    assert report.changed_count == 1
    assert report.candidates[0].valence_adjusted is False
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["valence_adjusted_count"] == 0


def test_valence_constraint_keeps_two_co2_double_bonds() -> None:
    mol = Molecule(
        name="co2",
        path="",
        atoms=[Atom("O", -1.22, 0.0, 0.0), Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.22, 0.0, 0.0)],
        bonds=[Bond(0, 1), Bond(1, 2)],
    )

    report = infer_bond_orders(mol, apply=True)

    assert [bond.order for bond in mol.bonds] == [2, 2]
    assert report.changed_count == 2
    assert not any(candidate.valence_adjusted for candidate in report.candidates)


def test_valence_constraint_preserves_explicit_orders_and_reports_unresolved_overvalence() -> None:
    mol = Molecule(
        name="explicit_overvalent_carbon",
        path="",
        atoms=[
            Atom("C", 0.0, 0.0, 0.0),
            Atom("O", 1.22, 0.0, 0.0),
            Atom("H", -1.08, 0.0, 0.0),
            Atom("H", 0.0, 1.08, 0.0),
            Atom("H", 0.0, 0.0, 1.08),
        ],
        bonds=[Bond(0, 1, 2), Bond(0, 2), Bond(0, 3), Bond(0, 4)],
    )

    report = infer_bond_orders(mol, apply=True)

    assert mol.bonds[0].order == 2
    assert report.changed_count == 0
    assert report.candidates[0].reason == "preserve_current_order:explicit"
    assert any(warning.startswith("valence_constraint_unresolved:") for warning in report.warnings)
