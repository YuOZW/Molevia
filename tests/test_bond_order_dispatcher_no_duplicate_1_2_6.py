from __future__ import annotations

from pathlib import Path

from molecule_editor.core.bond_order_inference import (
    BOND_ORDER_INFERENCE_SUMMARY_KEY,
    apply_auto_bond_order_inference_if_needed,
    has_applied_bond_order_inference_report,
    infer_bond_orders,
    store_bond_order_inference_report,
)
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.molecule_io import read_structure_file
from molecule_editor.io.file_dispatcher import read_molecules_for_path


def _write_formaldehyde_xyz(path: Path) -> None:
    path.write_text(
        "4\nformaldehyde\n"
        "C 0.0000 0.0000 0.0000\n"
        "O 1.2300 0.0000 0.0000\n"
        "H -0.6000 0.9300 0.0000\n"
        "H -0.6000 -0.9300 0.0000\n",
        encoding="utf-8",
    )


def test_lazy_dispatcher_does_not_repeat_reader_level_bond_order_inference_1_2_6(
    tmp_path: Path, monkeypatch
) -> None:
    import molecule_editor.core.bond_order_inference as bond_order_inference

    path = tmp_path / "formaldehyde.xyz"
    _write_formaldehyde_xyz(path)
    calls = 0
    original = bond_order_inference.infer_bond_orders

    def spy_infer_bond_orders(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(bond_order_inference, "infer_bond_orders", spy_infer_bond_orders)

    mol = read_molecules_for_path(str(path))[0]

    assert calls == 1
    assert [int(bond.order) for bond in mol.bonds].count(2) == 1
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["changed_count"] == 1


def test_legacy_read_structure_file_does_not_repeat_reader_level_bond_order_inference_1_2_6(
    tmp_path: Path, monkeypatch
) -> None:
    import molecule_editor.core.bond_order_inference as bond_order_inference

    path = tmp_path / "formaldehyde.xyz"
    _write_formaldehyde_xyz(path)
    calls = 0
    original = bond_order_inference.infer_bond_orders

    def spy_infer_bond_orders(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(bond_order_inference, "infer_bond_orders", spy_infer_bond_orders)

    mol = read_structure_file(str(path))[0]

    assert calls == 1
    assert [int(bond.order) for bond in mol.bonds].count(2) == 1
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["changed_count"] == 1


def test_apply_if_needed_skips_matching_applied_report_1_2_6(monkeypatch) -> None:
    import molecule_editor.core.bond_order_inference as bond_order_inference

    mol = Molecule(
        name="co",
        path="co.xyz",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.23, 0.0, 0.0)],
        bonds=[Bond(0, 1, 1)],
        source_format="xyz",
    )
    report = infer_bond_orders(mol, apply=True)
    assert report.changed_count == 1
    assert has_applied_bond_order_inference_report(mol, mode="conservative") is True

    def fail_infer(*args, **kwargs):  # pragma: no cover - should never run
        raise AssertionError("bond-order inference should not repeat")

    monkeypatch.setattr(bond_order_inference, "infer_bond_orders", fail_infer)

    assert apply_auto_bond_order_inference_if_needed(mol, mode="conservative") is None


def test_apply_if_needed_does_not_skip_preview_report_1_2_6(monkeypatch) -> None:
    import molecule_editor.core.bond_order_inference as bond_order_inference

    mol = Molecule(
        name="co",
        path="co.xyz",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.23, 0.0, 0.0)],
        bonds=[Bond(0, 1, 1)],
        source_format="xyz",
    )
    preview = infer_bond_orders(mol, apply=False)
    store_bond_order_inference_report(mol, preview)
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["applied"] is False
    assert has_applied_bond_order_inference_report(mol, mode="conservative") is False

    calls = 0
    original = bond_order_inference.infer_bond_orders

    def spy_infer_bond_orders(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(bond_order_inference, "infer_bond_orders", spy_infer_bond_orders)

    applied = apply_auto_bond_order_inference_if_needed(mol, mode="conservative")

    assert calls == 1
    assert applied is not None
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["applied"] is True
