from __future__ import annotations

from pathlib import Path

from molecule_editor.core.bond_order_inference import (
    BOND_ORDER_INFERENCE_SUMMARY_KEY,
    apply_auto_bond_order_inference,
    mark_explicit_bond_orders,
    should_auto_infer_bond_orders,
)
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.molecule_io import read_mol, read_pdb


def _co_single(source_format: str, *, explicit: bool = False) -> Molecule:
    mol = Molecule(
        name="co",
        path=f"co.{source_format}",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.23, 0.0, 0.0)],
        bonds=[Bond(0, 1, 1)],
        source_format=source_format,
    )
    if explicit:
        mark_explicit_bond_orders(mol, source="unit-test")
    return mol


def test_auto_bond_order_inference_is_not_source_format_gated_1_1_192() -> None:
    mol = _co_single("pdb")

    report = apply_auto_bond_order_inference(mol, mode="conservative")

    assert report is not None
    assert [int(bond.order) for bond in mol.bonds] == [2]
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["changed_count"] == 1


def test_auto_bond_order_inference_runs_for_unknown_source_without_explicit_orders_1_1_192() -> None:
    mol = _co_single("third_party_cartesian_dump")

    assert should_auto_infer_bond_orders(mol, mode="conservative") is True
    assert apply_auto_bond_order_inference(mol, mode="conservative") is not None
    assert [int(bond.order) for bond in mol.bonds] == [2]


def test_explicit_bond_order_metadata_blocks_auto_inference_independent_of_source_1_1_192() -> None:
    mol = _co_single("xyz", explicit=True)

    report = apply_auto_bond_order_inference(mol, mode="conservative")

    assert report is None
    assert [int(bond.order) for bond in mol.bonds] == [1]
    assert BOND_ORDER_INFERENCE_SUMMARY_KEY not in mol.metadata


def test_mol_reader_marks_file_bond_orders_as_explicit_1_1_192(tmp_path: Path) -> None:
    path = tmp_path / "explicit_single.mol"
    path.write_text(
        "explicit single\n"
        "Molevia test\n"
        "\n"
        "  2  1  0  0  0  0            999 V2000\n"
        "    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "    1.2300    0.0000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "  1  2  1  0  0  0  0\n"
        "M  END\n",
        encoding="utf-8",
    )

    mol = read_mol(str(path))

    assert mol.metadata.get("explicit_bond_orders") is True
    assert [int(bond.order) for bond in mol.bonds] == [1]
    assert BOND_ORDER_INFERENCE_SUMMARY_KEY not in mol.metadata


def test_pdb_without_explicit_bond_orders_can_be_auto_inferred_1_1_192(tmp_path: Path) -> None:
    path = tmp_path / "co.pdb"
    path.write_text(
        "HETATM    1  C   MOL A   1       0.000   0.000   0.000  1.00  0.00           C\n"
        "HETATM    2  O   MOL A   1       1.230   0.000   0.000  1.00  0.00           O\n"
        "CONECT    1    2\n"
        "END\n",
        encoding="utf-8",
    )

    mol = read_pdb(str(path))

    assert mol.metadata.get("explicit_bond_orders") is not True
    assert [int(bond.order) for bond in mol.bonds] == [2]
