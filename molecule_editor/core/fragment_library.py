from __future__ import annotations

"""Reusable fragment library and user-fragment persistence helpers."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping

FRAGMENT_LIBRARY_SCHEMA_VERSION = 2

from molecule_editor.core.fragment_templates import (
    FragmentTemplate,
    fragment_template_from_mapping,
    load_fragment_templates,
    builtin_fragment_templates,
    fragment_template_from_molecule,
)
from molecule_editor.core.models import Molecule


def _template(data: dict) -> FragmentTemplate:
    return fragment_template_from_mapping(data)


def stage17_fragment_templates() -> dict[str, FragmentTemplate]:
    """Common ring/chain/substituent fragments used by the builder palette."""

    items = [
        {
            "id": "ethyl",
            "name": "Ethyl",
            "category": "alkyl-chain",
            "anchor_atom_index": 0,
            "leaving_atom_indices": [1],
            "atoms": [
                {"symbol": "C", "x": 0.0, "y": 0.0, "z": 0.0},
                {"symbol": "H", "x": -1.09, "y": 0.0, "z": 0.0},
                {"symbol": "C", "x": 1.52, "y": 0.0, "z": 0.0},
                {"symbol": "H", "x": 1.88, "y": 1.03, "z": 0.0},
                {"symbol": "H", "x": 1.88, "y": -0.52, "z": 0.89},
                {"symbol": "H", "x": 1.88, "y": -0.52, "z": -0.89},
            ],
            "bonds": [{"i": 0, "j": 1}, {"i": 0, "j": 2}, {"i": 2, "j": 3}, {"i": 2, "j": 4}, {"i": 2, "j": 5}],
        },
        {
            "id": "phenyl",
            "name": "Phenyl",
            "category": "ring-aromatic",
            "anchor_atom_index": 0,
            "leaving_atom_indices": [6],
            "atoms": [
                {"symbol": "C", "x": 1.40, "y": 0.00, "z": 0.0},
                {"symbol": "C", "x": 0.70, "y": 1.21, "z": 0.0},
                {"symbol": "C", "x": -0.70, "y": 1.21, "z": 0.0},
                {"symbol": "C", "x": -1.40, "y": 0.00, "z": 0.0},
                {"symbol": "C", "x": -0.70, "y": -1.21, "z": 0.0},
                {"symbol": "C", "x": 0.70, "y": -1.21, "z": 0.0},
                {"symbol": "H", "x": 2.48, "y": 0.00, "z": 0.0},
            ],
            "bonds": [
                {"i": 0, "j": 1, "order": 4}, {"i": 1, "j": 2, "order": 4}, {"i": 2, "j": 3, "order": 4},
                {"i": 3, "j": 4, "order": 4}, {"i": 4, "j": 5, "order": 4}, {"i": 5, "j": 0, "order": 4}, {"i": 0, "j": 6},
            ],
        },
        {
            "id": "cyclohexyl",
            "name": "Cyclohexyl",
            "category": "ring-aliphatic",
            "anchor_atom_index": 0,
            "leaving_atom_indices": [6],
            "atoms": [
                {"symbol": "C", "x": 1.53, "y": 0.00, "z": 0.20},
                {"symbol": "C", "x": 0.77, "y": 1.32, "z": -0.20},
                {"symbol": "C", "x": -0.77, "y": 1.32, "z": 0.20},
                {"symbol": "C", "x": -1.53, "y": 0.00, "z": -0.20},
                {"symbol": "C", "x": -0.77, "y": -1.32, "z": 0.20},
                {"symbol": "C", "x": 0.77, "y": -1.32, "z": -0.20},
                {"symbol": "H", "x": 2.62, "y": 0.00, "z": 0.20},
            ],
            "bonds": [{"i": 0, "j": 1}, {"i": 1, "j": 2}, {"i": 2, "j": 3}, {"i": 3, "j": 4}, {"i": 4, "j": 5}, {"i": 5, "j": 0}, {"i": 0, "j": 6}],
        },
        {
            "id": "cyano",
            "name": "Cyano",
            "category": "common-substituent",
            "anchor_atom_index": 0,
            "leaving_atom_indices": [2],
            "atoms": [
                {"symbol": "C", "x": 0.0, "y": 0.0, "z": 0.0},
                {"symbol": "N", "x": 1.16, "y": 0.0, "z": 0.0},
                {"symbol": "H", "x": -1.09, "y": 0.0, "z": 0.0},
            ],
            "bonds": [{"i": 0, "j": 1, "order": 3}, {"i": 0, "j": 2}],
        },
        {
            "id": "fluoro",
            "name": "Fluoro",
            "category": "halogen",
            "anchor_atom_index": 0,
            "leaving_atom_indices": [],
            "atoms": [{"symbol": "F", "x": 0.0, "y": 0.0, "z": 0.0}],
            "bonds": [],
        },
        {
            "id": "chloro",
            "name": "Chloro",
            "category": "halogen",
            "anchor_atom_index": 0,
            "leaving_atom_indices": [],
            "atoms": [{"symbol": "Cl", "x": 0.0, "y": 0.0, "z": 0.0}],
            "bonds": [],
        },
    ]
    return {t.template_id: t for t in (_template(item) for item in items)}



def priority5_fragment_templates() -> dict[str, FragmentTemplate]:
    """Additional fragments for GaussView-like builder palettes.

    Coordinates are intentionally compact template geometries.  They are not a
    substitute for force-field optimization; the attach engine and cleaner can
    refine the resulting geometry after insertion.
    """

    items = [
        {
            "id": "vinyl", "name": "Vinyl", "category": "alkenyl-chain", "anchor_atom_index": 0,
            "leaving_atom_indices": [2], "tags": ["chain", "alkene", "substituent"], "preferred_geometry": "sp2",
            "atoms": [
                {"symbol": "C", "x": 0.0, "y": 0.0, "z": 0.0}, {"symbol": "C", "x": 1.34, "y": 0.0, "z": 0.0},
                {"symbol": "H", "x": -1.08, "y": 0.0, "z": 0.0}, {"symbol": "H", "x": 1.84, "y": 0.93, "z": 0.0},
                {"symbol": "H", "x": 1.84, "y": -0.93, "z": 0.0},
            ],
            "bonds": [{"i": 0, "j": 1, "order": 2}, {"i": 0, "j": 2}, {"i": 1, "j": 3}, {"i": 1, "j": 4}],
        },
        {
            "id": "ethynyl", "name": "Ethynyl", "category": "alkynyl-chain", "anchor_atom_index": 0,
            "leaving_atom_indices": [2], "tags": ["chain", "alkyne", "linear"], "preferred_geometry": "linear",
            "atoms": [{"symbol": "C", "x": 0, "y": 0, "z": 0}, {"symbol": "C", "x": 1.20, "y": 0, "z": 0}, {"symbol": "H", "x": -1.06, "y": 0, "z": 0}, {"symbol": "H", "x": 2.26, "y": 0, "z": 0}],
            "bonds": [{"i": 0, "j": 1, "order": 3}, {"i": 0, "j": 2}, {"i": 1, "j": 3}],
        },
        {
            "id": "isopropyl", "name": "Isopropyl", "category": "alkyl-chain", "anchor_atom_index": 0,
            "leaving_atom_indices": [1], "tags": ["chain", "branched", "alkyl"], "preferred_geometry": "tetrahedral",
            "atoms": [
                {"symbol": "C", "x": 0, "y": 0, "z": 0}, {"symbol": "H", "x": -1.09, "y": 0, "z": 0},
                {"symbol": "C", "x": 1.50, "y": 0.88, "z": 0}, {"symbol": "C", "x": 1.50, "y": -0.88, "z": 0},
                {"symbol": "H", "x": 1.78, "y": 1.48, "z": 0.86}, {"symbol": "H", "x": 1.78, "y": 1.48, "z": -0.86},
                {"symbol": "H", "x": 2.30, "y": 0.23, "z": 0}, {"symbol": "H", "x": 1.78, "y": -1.48, "z": 0.86},
                {"symbol": "H", "x": 1.78, "y": -1.48, "z": -0.86}, {"symbol": "H", "x": 2.30, "y": -0.23, "z": 0},
            ],
            "bonds": [{"i": 0, "j": 1}, {"i": 0, "j": 2}, {"i": 0, "j": 3}, {"i": 2, "j": 4}, {"i": 2, "j": 5}, {"i": 2, "j": 6}, {"i": 3, "j": 7}, {"i": 3, "j": 8}, {"i": 3, "j": 9}],
        },
        {
            "id": "formyl", "name": "Formyl", "category": "carbonyl", "anchor_atom_index": 0,
            "leaving_atom_indices": [2], "tags": ["aldehyde", "carbonyl"], "preferred_geometry": "sp2",
            "atoms": [{"symbol": "C", "x": 0, "y": 0, "z": 0}, {"symbol": "O", "x": 1.22, "y": 0, "z": 0}, {"symbol": "H", "x": -1.10, "y": 0, "z": 0}, {"symbol": "H", "x": -0.32, "y": 1.02, "z": 0}],
            "bonds": [{"i": 0, "j": 1, "order": 2}, {"i": 0, "j": 2}, {"i": 0, "j": 3}],
        },
        {
            "id": "acetyl", "name": "Acetyl", "category": "carbonyl", "anchor_atom_index": 0,
            "leaving_atom_indices": [2], "tags": ["ketone", "carbonyl", "protecting"], "preferred_geometry": "sp2",
            "atoms": [{"symbol": "C", "x": 0, "y": 0, "z": 0}, {"symbol": "O", "x": 1.22, "y": 0, "z": 0}, {"symbol": "H", "x": -1.10, "y": 0, "z": 0}, {"symbol": "C", "x": -0.55, "y": 1.35, "z": 0}, {"symbol": "H", "x": -0.08, "y": 1.95, "z": 0.75}, {"symbol": "H", "x": -0.08, "y": 1.95, "z": -0.75}, {"symbol": "H", "x": -1.62, "y": 1.41, "z": 0}],
            "bonds": [{"i": 0, "j": 1, "order": 2}, {"i": 0, "j": 2}, {"i": 0, "j": 3}, {"i": 3, "j": 4}, {"i": 3, "j": 5}, {"i": 3, "j": 6}],
        },
        {
            "id": "methoxy", "name": "Methoxy", "category": "ether", "anchor_atom_index": 0,
            "leaving_atom_indices": [1], "tags": ["oxygen", "ether", "substituent"], "preferred_geometry": "bent",
            "atoms": [{"symbol": "O", "x": 0, "y": 0, "z": 0}, {"symbol": "H", "x": -0.96, "y": 0, "z": 0}, {"symbol": "C", "x": 1.43, "y": 0, "z": 0}, {"symbol": "H", "x": 1.80, "y": 1.03, "z": 0}, {"symbol": "H", "x": 1.80, "y": -0.52, "z": 0.89}, {"symbol": "H", "x": 1.80, "y": -0.52, "z": -0.89}],
            "bonds": [{"i": 0, "j": 1}, {"i": 0, "j": 2}, {"i": 2, "j": 3}, {"i": 2, "j": 4}, {"i": 2, "j": 5}],
        },
        {
            "id": "benzyl", "name": "Benzyl", "category": "ring-aromatic", "anchor_atom_index": 0,
            "leaving_atom_indices": [1], "tags": ["aromatic", "benzyl", "protecting"], "preferred_geometry": "sp3-anchor",
            "atoms": [{"symbol": "C", "x": 0, "y": 0, "z": 0}, {"symbol": "H", "x": -1.09, "y": 0, "z": 0}, {"symbol": "C", "x": 1.50, "y": 0, "z": 0}, {"symbol": "C", "x": 2.20, "y": 1.21, "z": 0}, {"symbol": "C", "x": 3.60, "y": 1.21, "z": 0}, {"symbol": "C", "x": 4.30, "y": 0, "z": 0}, {"symbol": "C", "x": 3.60, "y": -1.21, "z": 0}, {"symbol": "C", "x": 2.20, "y": -1.21, "z": 0}],
            "bonds": [{"i": 0, "j": 1}, {"i": 0, "j": 2}, {"i": 2, "j": 3, "order": 4}, {"i": 3, "j": 4, "order": 4}, {"i": 4, "j": 5, "order": 4}, {"i": 5, "j": 6, "order": 4}, {"i": 6, "j": 7, "order": 4}, {"i": 7, "j": 2, "order": 4}],
        },
        {
            "id": "boc", "name": "Boc", "category": "protecting-group", "anchor_atom_index": 0,
            "leaving_atom_indices": [1], "tags": ["protecting", "carbamate", "tert-butyl"], "preferred_geometry": "sp2",
            "atoms": [{"symbol": "O", "x": 0, "y": 0, "z": 0}, {"symbol": "H", "x": -0.96, "y": 0, "z": 0}, {"symbol": "C", "x": 1.35, "y": 0, "z": 0}, {"symbol": "O", "x": 2.55, "y": 0, "z": 0}, {"symbol": "O", "x": 1.05, "y": 1.18, "z": 0}, {"symbol": "C", "x": 3.85, "y": 0, "z": 0}, {"symbol": "C", "x": 4.45, "y": 1.20, "z": 0}, {"symbol": "C", "x": 4.45, "y": -0.60, "z": 1.04}, {"symbol": "C", "x": 4.45, "y": -0.60, "z": -1.04}],
            "bonds": [{"i": 0, "j": 1}, {"i": 0, "j": 2}, {"i": 2, "j": 3}, {"i": 2, "j": 4, "order": 2}, {"i": 3, "j": 5}, {"i": 5, "j": 6}, {"i": 5, "j": 7}, {"i": 5, "j": 8}],
        },
        {
            "id": "water", "name": "Water", "category": "solvent", "anchor_atom_index": 0,
            "leaving_atom_indices": [1], "tags": ["solvent", "oxygen"], "preferred_geometry": "bent",
            "atoms": [{"symbol": "O", "x": 0, "y": 0, "z": 0}, {"symbol": "H", "x": -0.96, "y": 0, "z": 0}, {"symbol": "H", "x": 0.24, "y": 0.93, "z": 0}],
            "bonds": [{"i": 0, "j": 1}, {"i": 0, "j": 2}],
        },
        {
            "id": "sodium_ion", "name": "Sodium ion", "category": "ion", "anchor_atom_index": 0,
            "leaving_atom_indices": [], "tags": ["ion", "metal", "cation"], "preferred_geometry": "single-atom",
            "atoms": [{"symbol": "Na", "x": 0, "y": 0, "z": 0, "charge": 1}], "bonds": [],
        },
        {
            "id": "chloride_ion", "name": "Chloride ion", "category": "ion", "anchor_atom_index": 0,
            "leaving_atom_indices": [], "tags": ["ion", "anion", "halide"], "preferred_geometry": "single-atom",
            "atoms": [{"symbol": "Cl", "x": 0, "y": 0, "z": 0, "charge": -1}], "bonds": [],
        },
        {
            "id": "ethylene_repeat", "name": "Ethylene repeat", "category": "polymer-repeat", "anchor_atom_index": 0,
            "leaving_atom_indices": [1], "tags": ["polymer", "repeat", "alkyl"], "preferred_geometry": "zigzag",
            "atoms": [{"symbol": "C", "x": 0, "y": 0, "z": 0}, {"symbol": "H", "x": -1.09, "y": 0, "z": 0}, {"symbol": "C", "x": 1.54, "y": 0, "z": 0}, {"symbol": "H", "x": 0, "y": 1.09, "z": 0}, {"symbol": "H", "x": 1.54, "y": -1.09, "z": 0}],
            "bonds": [{"i": 0, "j": 1}, {"i": 0, "j": 2}, {"i": 0, "j": 3}, {"i": 2, "j": 4}],
        },
    ]
    return {t.template_id: t for t in (_template(item) for item in items)}

def default_fragment_templates() -> dict[str, FragmentTemplate]:
    templates = dict(builtin_fragment_templates())
    templates.update(stage17_fragment_templates())
    templates.update(priority5_fragment_templates())
    return templates


@dataclass
class FragmentLibrary:
    templates: dict[str, FragmentTemplate] = field(default_factory=default_fragment_templates)
    user_templates: dict[str, FragmentTemplate] = field(default_factory=dict)

    def all_templates(self) -> dict[str, FragmentTemplate]:
        out = dict(self.templates)
        out.update(self.user_templates)
        return out

    def get(self, template_id: str) -> FragmentTemplate:
        key = str(template_id)
        templates = self.all_templates()
        if key not in templates:
            raise KeyError(key)
        return templates[key]

    def by_category(self) -> dict[str, list[FragmentTemplate]]:
        grouped: dict[str, list[FragmentTemplate]] = {}
        for template in self.all_templates().values():
            grouped.setdefault(template.category or "common", []).append(template)
        return {key: sorted(value, key=lambda t: t.name.lower()) for key, value in sorted(grouped.items())}

    def search(self, query: str = "", *, category: str = "", tags: Iterable[str] = ()) -> list[FragmentTemplate]:
        return search_templates(self.all_templates().values(), query=query, category=category, tags=tags)

    def add_user_template(self, template: FragmentTemplate) -> None:
        template.validate()
        self.user_templates[template.template_id] = template

    def add_user_template_from_molecule(
        self,
        mol: Molecule,
        *,
        template_id: str,
        name: str | None = None,
        anchor_atom_index: int = 0,
        leaving_atom_indices: tuple[int, ...] = (),
        attach_bond_order: int = 1,
    ) -> FragmentTemplate:
        template = fragment_template_from_molecule(
            mol,
            template_id=template_id,
            name=name,
            anchor_atom_index=anchor_atom_index,
            leaving_atom_indices=leaving_atom_indices,
            attach_bond_order=attach_bond_order,
        )
        self.add_user_template(template)
        return template

    def save_user_templates(self, path: str | Path) -> None:
        data = {"schema_version": FRAGMENT_LIBRARY_SCHEMA_VERSION, "fragments": [template_to_mapping(t) for t in sorted(self.user_templates.values(), key=lambda t: t.template_id)]}
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def load_user_templates(self, path: str | Path) -> None:
        for template in load_fragment_templates(path):
            self.add_user_template(template)


def template_to_mapping(template: FragmentTemplate) -> dict:
    return {
        "id": template.template_id,
        "name": template.name,
        "category": template.category,
        "anchor_atom_index": template.anchor_atom_index,
        "leaving_atom_indices": list(template.leaving_atom_indices),
        "attach_bond_order": template.attach_bond_order,
        "orientation_rule": template.orientation_rule,
        "atoms": [
            {"symbol": a.symbol, "x": a.x, "y": a.y, "z": a.z, "charge": a.charge, "properties": dict(a.properties)}
            for a in template.atoms
        ],
        "bonds": [{"i": b.i, "j": b.j, "order": b.order, "properties": dict(b.properties)} for b in template.bonds],
        **dict(template.metadata),
    }



def fragment_template_tags(template: FragmentTemplate) -> tuple[str, ...]:
    raw = template.metadata.get("tags", ()) if isinstance(template.metadata, dict) else ()
    if isinstance(raw, str):
        values = [part.strip() for part in raw.replace(";", ",").split(",")]
    elif isinstance(raw, Iterable):
        values = [str(part).strip() for part in raw]
    else:
        values = []
    values.extend([template.category, template.name])
    return tuple(sorted({value.lower() for value in values if value}))


def fragment_preferred_geometry(template: FragmentTemplate) -> str:
    value = template.metadata.get("preferred_geometry", "") if isinstance(template.metadata, dict) else ""
    return str(value or "")


def search_templates(
    templates: Iterable[FragmentTemplate],
    *,
    query: str = "",
    category: str = "",
    tags: Iterable[str] = (),
) -> list[FragmentTemplate]:
    q = str(query or "").strip().lower()
    cat = str(category or "").strip().lower()
    requested_tags = {str(tag).strip().lower() for tag in tags if str(tag).strip()}
    out: list[FragmentTemplate] = []
    for template in templates:
        template_tags = set(fragment_template_tags(template))
        searchable = " ".join([template.template_id, template.name, template.category, fragment_preferred_geometry(template), *sorted(template_tags)]).lower()
        if cat and template.category.lower() != cat:
            continue
        if requested_tags and not requested_tags.issubset(template_tags):
            continue
        if q and q not in searchable:
            continue
        out.append(template)
    return sorted(out, key=lambda t: (t.category.lower(), t.name.lower(), t.template_id.lower()))


def validate_fragment_library_payload(data: Mapping[str, object]) -> tuple[str, ...]:
    warnings: list[str] = []
    version = data.get("schema_version", 1)
    try:
        int(version)
    except Exception:
        warnings.append("fragment library schema_version is not an integer")
    items = data.get("fragments", [])
    if not isinstance(items, list):
        warnings.append("fragment library must contain a fragments list")
        return tuple(warnings)
    seen: set[str] = set()
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            warnings.append(f"fragment #{i + 1} is not an object")
            continue
        try:
            template = fragment_template_from_mapping(item)
        except Exception as exc:
            warnings.append(f"fragment #{i + 1} is invalid: {exc}")
            continue
        if template.template_id in seen:
            warnings.append(f"duplicate fragment id: {template.template_id}")
        seen.add(template.template_id)
    return tuple(warnings)
