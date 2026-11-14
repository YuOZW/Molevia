from __future__ import annotations

from pathlib import Path

from molecule_editor.core.bond_order_inference import BOND_ORDER_INFERENCE_SUMMARY_KEY, apply_auto_bond_order_inference
from molecule_editor.core.coordinate_text_parser import parse_coordinate_text
from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.molecule_io import read_mol, read_xyz_all


def _orders(mol: Molecule) -> list[int]:
    return [int(b.order) for b in mol.bonds]


def test_xyz_load_applies_conservative_bond_order_inference(tmp_path: Path) -> None:
    path = tmp_path / "formaldehyde.xyz"
    path.write_text(
        "4\nformaldehyde\n"
        "C 0.0000 0.0000 0.0000\n"
        "O 1.2300 0.0000 0.0000\n"
        "H -0.6000 0.9300 0.0000\n"
        "H -0.6000 -0.9300 0.0000\n",
        encoding="utf-8",
    )

    mol = read_xyz_all(str(path))[0]

    assert 2 in _orders(mol)
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["method"] == "distance_valence_v1"
    assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["changed_count"] >= 1


def test_auto_bond_order_inference_off_preserves_single_orders(tmp_path: Path) -> None:
    path = tmp_path / "formaldehyde.xyz"
    path.write_text(
        "2\nco\nC 0 0 0\nO 1.23 0 0\n",
        encoding="utf-8",
    )

    mol = read_xyz_all(str(path), DocumentLoadOptions(auto_bond_order_inference="off"))[0]

    assert _orders(mol) == [1]
    assert BOND_ORDER_INFERENCE_SUMMARY_KEY not in mol.metadata


def test_coordinate_text_gaussian_orientation_applies_inference() -> None:
    text = """
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          6           0        0.000000    0.000000    0.000000
      2          8           0        1.230000    0.000000    0.000000
 ---------------------------------------------------------------------
"""

    parsed = parse_coordinate_text(text)

    assert parsed.format_key == "gaussian_orientation"
    assert _orders(parsed.molecule) == [2]
    assert parsed.molecule.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["changed_count"] == 1


def test_gaussian_fchk_source_format_is_auto_inference_target() -> None:
    mol = Molecule(
        name="fchk-like",
        path="sample.fchk",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.23, 0.0, 0.0)],
        bonds=[Bond(0, 1, 1)],
        source_format="gaussian_fchk",
    )

    report = apply_auto_bond_order_inference(mol, mode="conservative")

    assert report is not None
    assert _orders(mol) == [2]


def test_explicit_mol_bond_orders_are_not_reperceived(tmp_path: Path) -> None:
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

    assert _orders(mol) == [1]
    assert BOND_ORDER_INFERENCE_SUMMARY_KEY not in mol.metadata
