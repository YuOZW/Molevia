from __future__ import annotations

from molecule_editor.core.bond_order_inference import (
    BOND_ORDER_INFERENCE_DETAILS_KEY,
    BOND_ORDER_INFERENCE_SUMMARY_KEY,
    BondOrderCandidate,
    BondOrderInferenceReport,
    infer_bond_orders,
    store_bond_order_inference_report,
)
from molecule_editor.core.models import Atom, Bond, Molecule


def _mol_with_single_bond() -> Molecule:
    return Molecule(
        name="co",
        path="",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.43, 0.0, 0.0)],
        bonds=[Bond(0, 1, 1)],
    )


def test_empty_molecule_returns_safe_report() -> None:
    mol = Molecule(name="empty", path="", atoms=[], bonds=[])

    report = infer_bond_orders(mol, apply=False)

    assert isinstance(report, BondOrderInferenceReport)
    assert report.method == "distance_valence_v1"
    assert report.mode == "conservative"
    assert report.applied is False
    assert report.changed_count == 0
    assert report.ambiguous_count == 0
    assert report.skipped_count == 0
    assert report.candidates == ()
    assert BOND_ORDER_INFERENCE_SUMMARY_KEY not in mol.metadata


def test_bondless_molecule_can_store_metadata_when_apply_true() -> None:
    mol = Molecule(name="helium", path="", atoms=[Atom("He", 0.0, 0.0, 0.0)], bonds=[])

    report = infer_bond_orders(mol, apply=True)

    assert report.applied is True
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["method"] == "distance_valence_v1"
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["candidate_count"] == 0
    assert mol.metadata[BOND_ORDER_INFERENCE_DETAILS_KEY] == []


def test_single_bond_report_records_candidate_without_changing_order() -> None:
    mol = _mol_with_single_bond()

    report = infer_bond_orders(mol, apply=True)

    assert report.applied is True
    assert report.changed_count == 0
    assert len(report.candidates) == 1
    candidate = report.candidates[0]
    assert isinstance(candidate, BondOrderCandidate)
    assert candidate.bond_index == 0
    assert candidate.symbols == ("C", "O")
    assert candidate.current_order == 1
    assert candidate.proposed_order == 1
    assert candidate.distance == 1.43
    assert mol.bonds[0].order == 1
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["changed_count"] == 0
    assert mol.metadata[BOND_ORDER_INFERENCE_DETAILS_KEY][0]["assigned_order"] == 1
    assert mol.metadata[BOND_ORDER_INFERENCE_DETAILS_KEY][0]["atoms"] == [0, 1]


def test_apply_false_does_not_mutate_bonds_or_metadata() -> None:
    mol = _mol_with_single_bond()

    report = infer_bond_orders(mol, apply=False)

    assert report.applied is False
    assert mol.bonds[0].order == 1
    assert BOND_ORDER_INFERENCE_SUMMARY_KEY not in mol.metadata
    assert BOND_ORDER_INFERENCE_DETAILS_KEY not in mol.metadata


def test_store_bond_order_inference_report_serializes_summary_and_details() -> None:
    mol = _mol_with_single_bond()
    report = infer_bond_orders(mol, apply=False)

    store_bond_order_inference_report(mol, report)

    summary = mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]
    details = mol.metadata[BOND_ORDER_INFERENCE_DETAILS_KEY]
    assert summary["method"] == "distance_valence_v1"
    assert summary["mode"] == "conservative"
    assert summary["applied"] is False
    assert summary["candidate_count"] == 1
    assert isinstance(details, list)
    assert details[0]["symbols"] == ["C", "O"]
    assert details[0]["reason"] == "distance_match:C-O:single"


def test_invalid_bond_indices_are_reported_as_skipped() -> None:
    mol = Molecule(name="bad", path="", atoms=[Atom("C", 0.0, 0.0, 0.0)], bonds=[Bond(0, 3, 1)])

    report = infer_bond_orders(mol, apply=True)

    assert report.skipped_count == 1
    assert report.candidates[0].skipped is True
    assert report.candidates[0].reason == "skipped:invalid_atom_index"
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["skipped_count"] == 1
