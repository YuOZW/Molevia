from __future__ import annotations

import pytest

from molecule_editor.core.bond_order_inference import (
    BOND_ORDER_INFERENCE_DETAILS_KEY,
    BOND_ORDER_INFERENCE_SUMMARY_KEY,
    BondLengthReference,
    infer_bond_orders,
)
from molecule_editor.core.models import Atom, Bond, Molecule


def _diatomic(symbol_a: str, symbol_b: str, distance: float, order: int = 1) -> Molecule:
    return Molecule(
        name=f"{symbol_a}{symbol_b}",
        path="",
        atoms=[Atom(symbol_a, 0.0, 0.0, 0.0), Atom(symbol_b, float(distance), 0.0, 0.0)],
        bonds=[Bond(0, 1, order)],
    )


@pytest.mark.parametrize(
    ("symbols", "distance", "expected_order", "reason_fragment"),
    [
        (("C", "C"), 1.54, 1, "single"),
        (("C", "C"), 1.34, 2, "C=C"),
        (("C", "C"), 1.20, 3, "C#C"),
        (("C", "O"), 1.22, 2, "C=O"),
        (("C", "O"), 1.43, 1, "single"),
        (("C", "N"), 1.16, 3, "C#N"),
        (("N", "O"), 1.21, 2, "N=O"),
        (("P", "O"), 1.48, 2, "P=O"),
        (("S", "O"), 1.43, 2, "S=O"),
    ],
)
def test_distance_based_bond_order_assigns_clear_common_pairs(
    symbols: tuple[str, str], distance: float, expected_order: int, reason_fragment: str
) -> None:
    mol = _diatomic(symbols[0], symbols[1], distance)

    report = infer_bond_orders(mol, apply=True)

    assert report.applied is True
    assert mol.bonds[0].order == expected_order
    assert report.candidates[0].proposed_order == expected_order
    assert reason_fragment in report.candidates[0].reason
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["candidate_count"] == 1
    assert mol.metadata[BOND_ORDER_INFERENCE_DETAILS_KEY][0]["assigned_order"] == expected_order


def test_conservative_mode_assigns_cn_resonance_distance_as_aromatic_1_1_194() -> None:
    mol = _diatomic("C", "N", 1.35)

    report = infer_bond_orders(mol, apply=True)

    assert mol.bonds[0].order == 4
    assert report.changed_count == 1
    assert report.ambiguous_count == 0
    assert report.candidates[0].ambiguous is False
    assert report.candidates[0].reason.startswith("aromatic_distance")


def test_hydrogen_bonds_remain_single() -> None:
    mol = _diatomic("C", "H", 1.08)

    report = infer_bond_orders(mol, apply=True)

    assert mol.bonds[0].order == 1
    assert report.candidates[0].proposed_order == 1
    assert report.candidates[0].reason == "single_only:hydrogen"


def test_metal_bonds_are_skipped_and_kept_single() -> None:
    mol = _diatomic("Fe", "C", 1.80)

    report = infer_bond_orders(mol, apply=True)

    assert mol.bonds[0].order == 1
    assert report.skipped_count == 1
    assert report.candidates[0].skipped is True
    assert report.candidates[0].reason == "skipped:metal_bond"


def test_unknown_pairs_are_skipped_and_kept_single() -> None:
    mol = _diatomic("Xe", "F", 1.95)

    report = infer_bond_orders(mol, apply=True)

    assert mol.bonds[0].order == 1
    assert report.skipped_count == 1
    assert report.candidates[0].reason == "skipped:no_reference_length"


def test_apply_false_reports_distance_candidate_without_mutating() -> None:
    mol = _diatomic("C", "O", 1.22)

    report = infer_bond_orders(mol, apply=False)

    assert report.applied is False
    assert report.changed_count == 1
    assert report.candidates[0].proposed_order == 2
    assert mol.bonds[0].order == 1
    assert BOND_ORDER_INFERENCE_SUMMARY_KEY not in mol.metadata


def test_existing_explicit_higher_order_is_preserved_by_default() -> None:
    mol = _diatomic("C", "O", 1.43, order=2)

    report = infer_bond_orders(mol, apply=True)

    assert mol.bonds[0].order == 2
    assert report.changed_count == 0
    assert report.candidates[0].reason == "preserve_current_order:explicit"


def test_explicit_preservation_can_be_disabled_for_manual_reperception() -> None:
    mol = _diatomic("C", "O", 1.43, order=2)

    report = infer_bond_orders(mol, apply=True, preserve_explicit=False)

    assert mol.bonds[0].order == 1
    assert report.changed_count == 1
    assert report.candidates[0].reason.endswith(":single")


def test_reference_type_is_exported_for_future_table_tests() -> None:
    ref = BondLengthReference(("C", "O"), 2, 1.23, 0.06, "C=O")

    assert ref.key == ("C", "O")
