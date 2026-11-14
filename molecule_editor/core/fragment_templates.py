from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from molecule_editor.core.models import Atom, Bond, Molecule, normalize_bond_order


@dataclass(frozen=True)
class FragmentAtom:
    symbol: str
    x: float
    y: float
    z: float
    charge: float = 0.0
    properties: dict[str, Any] = field(default_factory=dict)

    def to_atom(self) -> Atom:
        return Atom(self.symbol, self.x, self.y, self.z, self.charge)


@dataclass(frozen=True)
class FragmentBond:
    i: int
    j: int
    order: int = 1
    properties: dict[str, Any] = field(default_factory=dict)

    def to_bond(self) -> Bond:
        return Bond(self.i, self.j, self.order)


@dataclass(frozen=True)
class FragmentTemplate:
    template_id: str
    name: str
    atoms: tuple[FragmentAtom, ...]
    bonds: tuple[FragmentBond, ...] = ()
    anchor_atom_index: int = 0
    leaving_atom_indices: tuple[int, ...] = ()
    attach_bond_order: int = 1
    orientation_rule: str = "replace_terminal_h"
    category: str = "common"
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if not self.atoms:
            raise ValueError("fragment template must contain at least one atom")
        if self.anchor_atom_index < 0 or self.anchor_atom_index >= len(self.atoms):
            raise ValueError("anchor_atom_index is out of range")
        for index in self.leaving_atom_indices:
            if index < 0 or index >= len(self.atoms):
                raise ValueError("leaving atom index is out of range")
        for bond in self.bonds:
            if bond.i < 0 or bond.i >= len(self.atoms) or bond.j < 0 or bond.j >= len(self.atoms):
                raise ValueError("fragment bond index is out of range")

    @property
    def anchor_atom(self) -> FragmentAtom:
        return self.atoms[self.anchor_atom_index]

    def to_molecule(self) -> Molecule:
        mol = Molecule(
            self.name,
            "",
            [a.to_atom() for a in self.atoms],
            [b.to_bond() for b in self.bonds],
            source_format="fragment_template",
            metadata={"fragment_template_id": self.template_id},
        )
        atom_props = [dict(atom.properties) for atom in self.atoms]
        bond_props = [dict(bond.properties) for bond in self.bonds]
        if atom_props:
            mol.metadata["atom_properties"] = atom_props
        if bond_props:
            mol.metadata["bond_properties"] = bond_props
        return mol


def _atom_from_mapping(data: dict[str, Any]) -> FragmentAtom:
    return FragmentAtom(
        symbol=str(data.get("symbol", "C")),
        x=float(data.get("x", 0.0)),
        y=float(data.get("y", 0.0)),
        z=float(data.get("z", 0.0)),
        charge=float(data.get("charge", 0.0)),
        properties=dict(data.get("properties", {})) if isinstance(data.get("properties", {}), dict) else {},
    )


def _bond_from_mapping(data: dict[str, Any]) -> FragmentBond:
    return FragmentBond(
        i=int(data.get("i", 0)),
        j=int(data.get("j", 0)),
        order=normalize_bond_order(data.get("order", 1)),
        properties=dict(data.get("properties", {})) if isinstance(data.get("properties", {}), dict) else {},
    )


def fragment_template_from_mapping(data: dict[str, Any]) -> FragmentTemplate:
    atoms = tuple(_atom_from_mapping(a) for a in data.get("atoms", []))
    bonds = tuple(_bond_from_mapping(b) for b in data.get("bonds", []))
    template = FragmentTemplate(
        template_id=str(data.get("id", data.get("template_id", data.get("name", "fragment")))),
        name=str(data.get("name", data.get("id", "Fragment"))),
        atoms=atoms,
        bonds=bonds,
        anchor_atom_index=int(data.get("anchor_atom_index", data.get("central_atom_index", 0))),
        leaving_atom_indices=tuple(int(i) for i in data.get("leaving_atom_indices", data.get("leaving_atoms", []))),
        attach_bond_order=normalize_bond_order(data.get("attach_bond_order", data.get("bond_order", 1))),
        orientation_rule=str(data.get("orientation_rule", "replace_terminal_h")),
        category=str(data.get("category", "common")),
        metadata={str(k): v for k, v in data.items() if k not in {"id", "template_id", "name", "atoms", "bonds", "anchor_atom_index", "central_atom_index", "leaving_atom_indices", "leaving_atoms", "attach_bond_order", "bond_order", "orientation_rule", "category"}},
    )
    template.validate()
    return template


def load_fragment_templates(path: str | Path) -> list[FragmentTemplate]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    items = raw.get("fragments", raw) if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError("fragment template file must contain a list or {'fragments': [...]} object")
    return [fragment_template_from_mapping(item) for item in items if isinstance(item, dict)]


def builtin_fragment_templates() -> dict[str, FragmentTemplate]:
    templates = [
        fragment_template_from_mapping(
            {
                "id": "methyl",
                "name": "Methyl",
                "category": "alkyl",
                "anchor_atom_index": 0,
                "leaving_atom_indices": [1],
                "attach_bond_order": 1,
                "atoms": [
                    {"symbol": "C", "x": 0.0, "y": 0.0, "z": 0.0},
                    {"symbol": "H", "x": -1.09, "y": 0.0, "z": 0.0},
                    {"symbol": "H", "x": 0.36, "y": 1.03, "z": 0.0},
                    {"symbol": "H", "x": 0.36, "y": -0.52, "z": 0.89},
                    {"symbol": "H", "x": 0.36, "y": -0.52, "z": -0.89},
                ],
                "bonds": [{"i": 0, "j": 1}, {"i": 0, "j": 2}, {"i": 0, "j": 3}, {"i": 0, "j": 4}],
            }
        ),
        fragment_template_from_mapping(
            {
                "id": "hydroxy",
                "name": "Hydroxy",
                "category": "heteroatom",
                "anchor_atom_index": 0,
                "leaving_atom_indices": [1],
                "attach_bond_order": 1,
                "atoms": [{"symbol": "O", "x": 0.0, "y": 0.0, "z": 0.0}, {"symbol": "H", "x": -0.96, "y": 0.0, "z": 0.0}],
                "bonds": [{"i": 0, "j": 1}],
            }
        ),
        fragment_template_from_mapping(
            {
                "id": "amino",
                "name": "Amino",
                "category": "heteroatom",
                "anchor_atom_index": 0,
                "leaving_atom_indices": [1],
                "attach_bond_order": 1,
                "atoms": [
                    {"symbol": "N", "x": 0.0, "y": 0.0, "z": 0.0},
                    {"symbol": "H", "x": -1.01, "y": 0.0, "z": 0.0},
                    {"symbol": "H", "x": 0.34, "y": 0.95, "z": 0.0},
                ],
                "bonds": [{"i": 0, "j": 1}, {"i": 0, "j": 2}],
            }
        ),
    ]
    return {t.template_id: t for t in templates}


def fragment_template_from_molecule(
    mol: Molecule,
    *,
    template_id: str,
    name: str | None = None,
    anchor_atom_index: int = 0,
    leaving_atom_indices: Sequence[int] = (),
    attach_bond_order: int = 1,
) -> FragmentTemplate:
    atom_props = mol.metadata.get("atom_properties", []) if isinstance(mol.metadata, dict) else []
    bond_props = mol.metadata.get("bond_properties", []) if isinstance(mol.metadata, dict) else []
    atoms = tuple(
        FragmentAtom(a.symbol, float(a.x), float(a.y), float(a.z), float(a.charge), dict(atom_props[i]) if i < len(atom_props) and isinstance(atom_props[i], dict) else {})
        for i, a in enumerate(mol.atoms)
    )
    bonds = tuple(
        FragmentBond(int(b.i), int(b.j), int(b.order), dict(bond_props[i]) if i < len(bond_props) and isinstance(bond_props[i], dict) else {})
        for i, b in enumerate(mol.bonds)
    )
    template = FragmentTemplate(
        template_id=str(template_id),
        name=str(name or mol.name or template_id),
        atoms=atoms,
        bonds=bonds,
        anchor_atom_index=int(anchor_atom_index),
        leaving_atom_indices=tuple(int(i) for i in leaving_atom_indices),
        attach_bond_order=attach_bond_order,
    )
    template.validate()
    return template
