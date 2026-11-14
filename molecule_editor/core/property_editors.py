from __future__ import annotations

"""GUI-neutral atom/bond property editor models."""

from dataclasses import dataclass, field
from typing import Any

from molecule_editor.core.chem_annotations import (
    AtomProperties,
    BondProperties,
    get_atom_properties,
    get_bond_properties,
    set_atom_properties,
    set_bond_properties,
)
from molecule_editor.core.models import AROMATIC_BOND_ORDER, Molecule, normalize_bond_order


@dataclass
class AtomPropertyEditModel:
    atom_index: int
    element: str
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
    def from_molecule(cls, mol: Molecule, atom_index: int) -> "AtomPropertyEditModel":
        idx = int(atom_index)
        if idx < 0 or idx >= len(mol.atoms):
            raise IndexError(idx)
        atom = mol.atoms[idx]
        props = get_atom_properties(mol, idx)
        return cls(
            atom_index=idx,
            element=atom.symbol,
            formal_charge=int(props.formal_charge),
            radical_electrons=int(props.radical_electrons),
            isotope=int(props.isotope),
            aromatic=bool(props.aromatic),
            chirality=str(props.chirality or ""),
            stereo_label=str(props.stereo_label or ""),
            atom_name=props.atom_name,
            residue_name=props.residue_name,
            chain_id=props.chain_id,
            residue_number=props.residue_number,
            frozen=bool(props.frozen),
            mol2_atom_type=props.mol2_atom_type,
            extra=dict(props.extra),
        )

    def validate(self) -> tuple[str, ...]:
        warnings: list[str] = []
        if not str(self.element or "").strip():
            warnings.append("元素記号が空です。")
        if not (-8 <= int(self.formal_charge) <= 8):
            warnings.append("形式電荷が通常範囲を大きく外れています。")
        if int(self.radical_electrons) < 0:
            warnings.append("ラジカル電子数は0以上にしてください。")
        if int(self.isotope) < 0:
            warnings.append("同位体質量数は0以上にしてください。")
        return tuple(warnings)

    def to_properties(self) -> AtomProperties:
        return AtomProperties(
            formal_charge=int(self.formal_charge),
            radical_electrons=max(0, int(self.radical_electrons)),
            isotope=max(0, int(self.isotope)),
            aromatic=bool(self.aromatic),
            chirality=str(self.chirality or ""),
            stereo_label=str(self.stereo_label or self.chirality or ""),
            atom_name=str(self.atom_name or ""),
            residue_name=str(self.residue_name or ""),
            chain_id=str(self.chain_id or ""),
            residue_number=int(self.residue_number) if self.residue_number not in (None, "") else None,
            frozen=bool(self.frozen),
            mol2_atom_type=str(self.mol2_atom_type or ""),
            extra=dict(self.extra),
        )


@dataclass
class BondPropertyEditModel:
    bond_index: int
    atom_i: int
    atom_j: int
    order: int = 1
    aromatic: bool = False
    dative: bool = False
    weak: bool = False
    frozen: bool = False
    order_label: str = ""
    stereo: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_molecule(cls, mol: Molecule, bond_index: int) -> "BondPropertyEditModel":
        idx = int(bond_index)
        if idx < 0 or idx >= len(mol.bonds):
            raise IndexError(idx)
        bond = mol.bonds[idx]
        props = get_bond_properties(mol, idx)
        return cls(
            bond_index=idx,
            atom_i=int(bond.i),
            atom_j=int(bond.j),
            order=int(bond.order),
            aromatic=bool(props.aromatic) or int(bond.order) == AROMATIC_BOND_ORDER,
            dative=bool(props.dative),
            weak=bool(props.weak),
            frozen=bool(props.frozen),
            order_label=props.order_label,
            stereo=str(props.stereo or ""),
            extra=dict(props.extra),
        )

    def validate(self) -> tuple[str, ...]:
        warnings: list[str] = []
        if int(self.atom_i) == int(self.atom_j):
            warnings.append("結合の両端が同じ原子です。")
        if normalize_bond_order(self.order) != int(self.order):
            warnings.append("結合次数は1〜4へ丸められます。")
        if self.aromatic and int(self.order) not in (1, AROMATIC_BOND_ORDER):
            warnings.append("芳香族指定と通常の多重結合指定が混在しています。")
        return tuple(warnings)

    def to_properties(self) -> BondProperties:
        aromatic = bool(self.aromatic)
        return BondProperties(
            aromatic=aromatic,
            dative=bool(self.dative),
            weak=bool(self.weak),
            frozen=bool(self.frozen),
            order_label="aromatic" if aromatic else str(self.order_label or ""),
            stereo=str(self.stereo or ""),
            extra=dict(self.extra),
        )


def commit_atom_property_model(mol: Molecule, model: AtomPropertyEditModel) -> tuple[str, ...]:
    warnings = model.validate()
    idx = int(model.atom_index)
    if idx < 0 or idx >= len(mol.atoms):
        raise IndexError(idx)
    symbol = str(model.element or "").strip()
    if symbol:
        mol.atoms[idx].symbol = symbol[0].upper() + symbol[1:].lower()
    set_atom_properties(mol, idx, model.to_properties())
    from molecule_editor.core.geometry_stats import mark_molecule_geometry_changed

    mark_molecule_geometry_changed(mol)
    mol.modified = True
    return warnings


def commit_bond_property_model(mol: Molecule, model: BondPropertyEditModel) -> tuple[str, ...]:
    warnings = model.validate()
    idx = int(model.bond_index)
    if idx < 0 or idx >= len(mol.bonds):
        raise IndexError(idx)
    mol.bonds[idx].order = AROMATIC_BOND_ORDER if model.aromatic else normalize_bond_order(model.order)
    set_bond_properties(mol, idx, model.to_properties())
    mol.modified = True
    return warnings


def metadata_loss_warnings_for_format(mol: Molecule, save_format: str) -> tuple[str, ...]:
    fmt = str(save_format or "").lower().lstrip(".")
    warnings: list[str] = []
    has_atom_props = bool(mol.metadata.get("atom_properties")) if isinstance(mol.metadata, dict) else False
    has_bond_props = bool(mol.metadata.get("bond_properties")) if isinstance(mol.metadata, dict) else False
    if fmt in {"xyz", "cube"} and (has_atom_props or has_bond_props):
        warnings.append("XYZ/Cube保存では形式電荷・同位体・residue等の化学注釈が失われます。")
    if fmt in {"mol", "sdf"} and has_atom_props:
        warnings.append("MOL/SDFではPDB residue/chainなど一部注釈が保持されない場合があります。")
    if fmt == "pdb" and has_bond_props:
        warnings.append("PDB保存では結合注釈や芳香族指定が保持されない場合があります。")
    return tuple(warnings)
