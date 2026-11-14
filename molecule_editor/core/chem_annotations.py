from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, MutableMapping, Sequence

from molecule_editor.core.models import AROMATIC_BOND_ORDER, Atom, Bond, Molecule, normalize_bond_order


ATOM_PROPERTIES_KEY = "atom_properties"
BOND_PROPERTIES_KEY = "bond_properties"
ANNOTATIONS_KEY = "chem_annotations"


@dataclass
class AtomProperties:
    """Optional chemistry metadata for one atom.

    Molevia's public ``Atom`` dataclass intentionally stays lightweight.  This
    companion object stores richer chemical semantics in ``Molecule.metadata``
    without breaking existing readers, renderers, or undo snapshots.
    """

    formal_charge: int = 0
    radical_electrons: int = 0
    isotope: int = 0
    aromatic: bool = False
    chirality: str = ""
    stereo_label: str = ""
    atom_name: str = ""
    residue_name: str = ""
    chain_id: str = ""
    residue_number: int | None = None
    frozen: bool = False
    mol2_atom_type: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, data: MutableMapping[str, Any] | dict[str, Any] | None) -> "AtomProperties":
        if not isinstance(data, dict):
            return cls()
        known = {
            "formal_charge",
            "radical_electrons",
            "isotope",
            "aromatic",
            "chirality",
            "stereo_label",
            "atom_name",
            "residue_name",
            "chain_id",
            "residue_number",
            "frozen",
            "mol2_atom_type",
        }
        residue_number = data.get("residue_number", None)
        try:
            residue_number = int(residue_number) if residue_number not in (None, "") else None
        except Exception:
            residue_number = None
        return cls(
            formal_charge=_safe_int(data.get("formal_charge", 0)),
            radical_electrons=_safe_int(data.get("radical_electrons", 0)),
            isotope=max(0, _safe_int(data.get("isotope", 0))),
            aromatic=bool(data.get("aromatic", False)),
            chirality=str(data.get("chirality", data.get("chiral", "")) or ""),
            stereo_label=str(data.get("stereo_label", data.get("cip_code", "")) or ""),
            atom_name=str(data.get("atom_name", "") or ""),
            residue_name=str(data.get("residue_name", "") or ""),
            chain_id=str(data.get("chain_id", "") or ""),
            residue_number=residue_number,
            frozen=bool(data.get("frozen", data.get("fixed", False))),
            mol2_atom_type=str(data.get("mol2_atom_type", "") or ""),
            extra={str(k): v for k, v in data.items() if k not in known},
        )

    def to_mapping(self) -> dict[str, Any]:
        data = asdict(self)
        extra = data.pop("extra", {}) or {}
        data.update(extra)
        return data


@dataclass
class BondProperties:
    """Optional chemistry metadata for one bond."""

    aromatic: bool = False
    dative: bool = False
    weak: bool = False
    frozen: bool = False
    order_label: str = ""
    stereo: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, data: MutableMapping[str, Any] | dict[str, Any] | None) -> "BondProperties":
        if not isinstance(data, dict):
            return cls()
        known = {"aromatic", "dative", "weak", "frozen", "order_label", "stereo"}
        return cls(
            aromatic=bool(data.get("aromatic", False)),
            dative=bool(data.get("dative", data.get("coordinate", False))),
            weak=bool(data.get("weak", False)),
            frozen=bool(data.get("frozen", False)),
            order_label=str(data.get("order_label", "") or ""),
            stereo=str(data.get("stereo", data.get("ez", "")) or ""),
            extra={str(k): v for k, v in data.items() if k not in known},
        )

    def to_mapping(self) -> dict[str, Any]:
        data = asdict(self)
        extra = data.pop("extra", {}) or {}
        data.update(extra)
        return data


@dataclass
class MoleculeAnnotations:
    atoms: list[AtomProperties]
    bonds: list[BondProperties]

    def to_metadata(self) -> dict[str, Any]:
        return {
            ATOM_PROPERTIES_KEY: [p.to_mapping() for p in self.atoms],
            BOND_PROPERTIES_KEY: [p.to_mapping() for p in self.bonds],
        }


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return int(default)


def _list_from_metadata(mol: Molecule, key: str) -> list[Any]:
    if not isinstance(mol.metadata, dict):
        mol.metadata = {}
    value = mol.metadata.get(key, [])
    return list(value) if isinstance(value, list) else []


def load_annotations(mol: Molecule) -> MoleculeAnnotations:
    """Return rich annotations, padding missing records to current size."""

    atom_raw = _list_from_metadata(mol, ATOM_PROPERTIES_KEY)
    bond_raw = _list_from_metadata(mol, BOND_PROPERTIES_KEY)
    atoms = [AtomProperties.from_mapping(atom_raw[i] if i < len(atom_raw) else None) for i in range(len(mol.atoms))]
    bonds = [BondProperties.from_mapping(bond_raw[i] if i < len(bond_raw) else None) for i in range(len(mol.bonds))]

    # Keep Atom.charge and formal_charge synchronized when only the legacy Atom
    # charge field is populated.
    for atom, props in zip(mol.atoms, atoms):
        if props.formal_charge == 0 and abs(float(atom.charge)) > 1.0e-12:
            rounded = round(float(atom.charge))
            if abs(float(atom.charge) - rounded) < 1.0e-6:
                props.formal_charge = int(rounded)

    for bond, props in zip(mol.bonds, bonds):
        if normalize_bond_order(bond.order) == AROMATIC_BOND_ORDER:
            props.aromatic = True
            if not props.order_label:
                props.order_label = "aromatic"
    return MoleculeAnnotations(atoms=atoms, bonds=bonds)


def store_annotations(mol: Molecule, annotations: MoleculeAnnotations) -> None:
    if not isinstance(mol.metadata, dict):
        mol.metadata = {}
    mol.metadata.update(annotations.to_metadata())
    mol.metadata[ANNOTATIONS_KEY] = {"schema": 1, "storage": "metadata"}
    for atom, props in zip(mol.atoms, annotations.atoms):
        atom.charge = float(props.formal_charge)


def ensure_annotations(mol: Molecule) -> MoleculeAnnotations:
    annotations = load_annotations(mol)
    store_annotations(mol, annotations)
    return annotations


def get_atom_properties(mol: Molecule, atom_index: int) -> AtomProperties:
    annotations = ensure_annotations(mol)
    return annotations.atoms[int(atom_index)]


def set_atom_properties(mol: Molecule, atom_index: int, properties: AtomProperties) -> None:
    annotations = ensure_annotations(mol)
    annotations.atoms[int(atom_index)] = properties
    store_annotations(mol, annotations)


def get_bond_properties(mol: Molecule, bond_index: int) -> BondProperties:
    annotations = ensure_annotations(mol)
    return annotations.bonds[int(bond_index)]


def set_bond_properties(mol: Molecule, bond_index: int, properties: BondProperties) -> None:
    annotations = ensure_annotations(mol)
    annotations.bonds[int(bond_index)] = properties
    store_annotations(mol, annotations)


def set_formal_charge(mol: Molecule, atom_index: int, charge: int) -> None:
    props = get_atom_properties(mol, atom_index)
    props.formal_charge = int(charge)
    set_atom_properties(mol, atom_index, props)


def mark_bond_aromatic(mol: Molecule, bond_index: int, aromatic: bool = True) -> None:
    bond = mol.bonds[int(bond_index)]
    props = get_bond_properties(mol, bond_index)
    props.aromatic = bool(aromatic)
    props.order_label = "aromatic" if aromatic else props.order_label
    if aromatic:
        bond.order = AROMATIC_BOND_ORDER
    set_bond_properties(mol, bond_index, props)


def append_atom_properties(mol: Molecule, properties: AtomProperties | None = None) -> None:
    annotations = ensure_annotations(mol)
    annotations.atoms.append(properties or AtomProperties())
    store_annotations(mol, annotations)


def append_bond_properties(mol: Molecule, properties: BondProperties | None = None) -> None:
    annotations = ensure_annotations(mol)
    annotations.bonds.append(properties or BondProperties())
    store_annotations(mol, annotations)


def remove_atom_properties(mol: Molecule, removed_indices: Iterable[int]) -> None:
    removed = {int(i) for i in removed_indices}
    annotations = ensure_annotations(mol)
    annotations.atoms = [p for i, p in enumerate(annotations.atoms) if i not in removed]
    store_annotations(mol, annotations)


def remove_bond_properties(mol: Molecule, removed_indices: Iterable[int]) -> None:
    removed = {int(i) for i in removed_indices}
    annotations = ensure_annotations(mol)
    annotations.bonds = [p for i, p in enumerate(annotations.bonds) if i not in removed]
    store_annotations(mol, annotations)
