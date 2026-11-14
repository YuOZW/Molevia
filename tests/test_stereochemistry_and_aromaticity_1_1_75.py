from __future__ import annotations

from pathlib import Path

from molecule_editor.core.chem_annotations import get_atom_properties, get_bond_properties, set_atom_properties, AtomProperties
from molecule_editor.core.models import AROMATIC_BOND_ORDER, Atom, Bond, Molecule
from molecule_editor.core.molecule_io import read_sdf_all, write_mol
from molecule_editor.core.stereochemistry import (
    AromaticDisplayMode,
    annotate_stereochemistry_and_aromaticity,
    detect_abnormal_valence_markers,
    detect_chiral_centers,
    detect_ez_bonds,
    kekulize_aromatic_display,
    perceive_aromatic_bonds,
    restore_aromatic_display,
)


def _tetrahedral_chiral_molecule() -> Molecule:
    return Molecule(
        name="chiral",
        path="",
        atoms=[
            Atom("C", 0.0, 0.0, 0.0),
            Atom("F", 1.0, 1.0, 1.0),
            Atom("Cl", -1.0, -1.0, 1.0),
            Atom("Br", -1.0, 1.0, -1.0),
            Atom("H", 1.0, -1.0, -1.0),
        ],
        bonds=[Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)],
        source_format="mol",
    )


def _benzene_alternating() -> Molecule:
    atoms = [
        Atom("C", 1.0, 0.0, 0.0),
        Atom("C", 0.5, 0.866, 0.0),
        Atom("C", -0.5, 0.866, 0.0),
        Atom("C", -1.0, 0.0, 0.0),
        Atom("C", -0.5, -0.866, 0.0),
        Atom("C", 0.5, -0.866, 0.0),
    ]
    bonds = [Bond(0, 1, 2), Bond(1, 2, 1), Bond(2, 3, 2), Bond(3, 4, 1), Bond(4, 5, 2), Bond(5, 0, 1)]
    return Molecule("benzene", "", atoms, bonds, source_format="mol")


def test_chiral_center_is_detected_and_annotated() -> None:
    mol = _tetrahedral_chiral_molecule()

    centers = detect_chiral_centers(mol)
    assert [c.atom_index for c in centers] == [0]
    assert centers[0].label in {"R", "S"}

    annotate_stereochemistry_and_aromaticity(mol)
    props = get_atom_properties(mol, 0)
    assert props.chirality in {"R", "S"}
    assert props.stereo_label == props.chirality


def test_ez_double_bond_is_detected_and_annotated() -> None:
    mol = Molecule(
        name="trans-1,2-dichloroethene",
        path="",
        atoms=[
            Atom("C", 0.0, 0.0, 0.0),
            Atom("C", 1.35, 0.0, 0.0),
            Atom("Cl", -0.5, 1.0, 0.0),
            Atom("H", -0.5, -1.0, 0.0),
            Atom("Cl", 1.85, -1.0, 0.0),
            Atom("H", 1.85, 1.0, 0.0),
        ],
        bonds=[Bond(0, 1, 2), Bond(0, 2), Bond(0, 3), Bond(1, 4), Bond(1, 5)],
        source_format="mol",
    )

    ez = detect_ez_bonds(mol)
    assert [(item.bond_index, item.label) for item in ez] == [(0, "E")]

    annotate_stereochemistry_and_aromaticity(mol)
    props = get_bond_properties(mol, 0)
    assert props.stereo == "E"


def test_aromatic_perception_and_kekule_toggle_preserves_aromatic_metadata() -> None:
    mol = _benzene_alternating()

    result = perceive_aromatic_bonds(mol, apply=True)
    assert set(result.aromatic_bond_indices) == set(range(6))
    assert {bond.order for bond in mol.bonds} == {AROMATIC_BOND_ORDER}
    assert all(get_atom_properties(mol, i).aromatic for i in range(6))

    kekulize_aromatic_display(mol)
    assert {bond.order for bond in mol.bonds} <= {1, 2}
    assert all(get_bond_properties(mol, i).aromatic for i in range(6))
    assert mol.metadata["aromatic_display_mode"] == AromaticDisplayMode.KEKULE.value

    restore_aromatic_display(mol)
    assert {bond.order for bond in mol.bonds} == {AROMATIC_BOND_ORDER}
    assert mol.metadata["aromatic_display_mode"] == AromaticDisplayMode.AROMATIC.value


def test_abnormal_valence_marker_skips_metal_coordination_exception() -> None:
    overvalent_carbon = Molecule(
        "overvalent carbon",
        "",
        [Atom("C", 0, 0, 0), *(Atom("H", i + 1, 0, 0) for i in range(5))],
        [Bond(0, i) for i in range(1, 6)],
    )
    markers = detect_abnormal_valence_markers(overvalent_carbon)
    assert [m.atom_index for m in markers] == [0]
    assert "exceeds" in markers[0].message

    octahedral_iron = Molecule(
        "iron complex",
        "",
        [Atom("Fe", 0, 0, 0), *(Atom("N", i + 1, 0, 0) for i in range(6))],
        [Bond(0, i) for i in range(1, 7)],
    )
    assert detect_abnormal_valence_markers(octahedral_iron) == []


def test_sdf_roundtrip_preserves_stereo_metadata(tmp_path: Path) -> None:
    mol = _tetrahedral_chiral_molecule()
    annotate_stereochemistry_and_aromaticity(mol)
    path = tmp_path / "chiral.sdf"

    write_mol(mol, str(path), sdf=True)
    loaded = read_sdf_all(str(path))[0]

    assert get_atom_properties(loaded, 0).chirality in {"R", "S"}
    assert get_atom_properties(loaded, 0).stereo_label == get_atom_properties(loaded, 0).chirality
