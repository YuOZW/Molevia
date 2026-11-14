from molecule_editor.core.chem_annotations import (
    AtomProperties,
    BondProperties,
    ensure_annotations,
    get_atom_properties,
    mark_bond_aromatic,
    set_atom_properties,
    set_formal_charge,
)
from molecule_editor.core.models import AROMATIC_BOND_ORDER, Atom, Bond, Molecule


def test_annotations_are_stored_in_metadata_without_extending_atom_dataclass() -> None:
    mol = Molecule("amine", "", [Atom("N", 0.0, 0.0, 0.0), Atom("H", 1.0, 0.0, 0.0)], [Bond(0, 1, 1)])

    set_formal_charge(mol, 0, 1)
    props = get_atom_properties(mol, 0)

    assert props.formal_charge == 1
    assert mol.atoms[0].charge == 1.0
    assert "atom_properties" in mol.metadata
    assert mol.metadata["atom_properties"][0]["formal_charge"] == 1


def test_atom_properties_preserve_pdb_and_mol2_fields() -> None:
    mol = Molecule("pdb", "", [Atom("C", 0.0, 0.0, 0.0)])
    props = AtomProperties(atom_name="CA", residue_name="ALA", chain_id="A", residue_number=12, mol2_atom_type="C.ar")

    set_atom_properties(mol, 0, props)
    roundtrip = get_atom_properties(mol, 0)

    assert roundtrip.atom_name == "CA"
    assert roundtrip.residue_name == "ALA"
    assert roundtrip.chain_id == "A"
    assert roundtrip.residue_number == 12
    assert roundtrip.mol2_atom_type == "C.ar"


def test_aromatic_bond_annotation_keeps_bond_order_compatible() -> None:
    mol = Molecule("ethene", "", [Atom("C", 0, 0, 0), Atom("C", 1.4, 0, 0)], [Bond(0, 1, 1)])

    mark_bond_aromatic(mol, 0)

    assert mol.bonds[0].order == AROMATIC_BOND_ORDER
    assert mol.metadata["bond_properties"][0]["aromatic"] is True
    assert mol.metadata["bond_properties"][0]["order_label"] == "aromatic"


def test_ensure_annotations_pads_to_current_atom_and_bond_counts() -> None:
    mol = Molecule("m", "", [Atom("C", 0, 0, 0), Atom("H", 1, 0, 0)], [Bond(0, 1, 1)])
    mol.metadata["atom_properties"] = [{"formal_charge": -1}]

    annotations = ensure_annotations(mol)

    assert len(annotations.atoms) == 2
    assert len(annotations.bonds) == 1
    assert annotations.atoms[0].formal_charge == -1
    assert annotations.atoms[1] == AtomProperties()
