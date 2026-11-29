"""User-assigned component roles for crystal figures without changing chemistry."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from math import isfinite

from molecule_editor.core.geometry_stats import geometry_revision
from molecule_editor.core.models import Atom, Bond, Molecule


ROLE_NAMES = ("host", "guest", "solvent", "counterion", "water", "other")
ROLE_SCOPES = ("displayed_molecule", "independent_molecule", "chemical_component")


@dataclass(frozen=True)
class ComponentRoleRow:
    component_id: int
    indices: tuple[int, ...]
    instances: tuple[str, ...]
    source_sites: tuple[int, ...]
    formula: str
    chemical_signature: str
    occupancy_min: float | None
    occupancy_max: float | None


def _component_signature(mol: Molecule, indices: list[int], bonds: list[Bond]) -> str:
    """Identify the labelled bond graph, including its stored bond orders."""
    from molecule_editor.core.rdkit_io import Chem, _rdkit_mol_from_molecule

    mapping = {old: new for new, old in enumerate(indices)}
    remapped = [Bond(mapping[b.i], mapping[b.j], b.order) for b in bonds]
    properties = mol.metadata.get("atom_properties") or []
    atoms, annotations = [], []
    for index in indices:
        atom = mol.atoms[index]
        entry = dict(properties[index]) if index < len(properties) and isinstance(properties[index], dict) else {}
        if atom.symbol in {"D", "T"}:
            atoms.append(Atom("H", atom.x, atom.y, atom.z, atom.charge))
            entry["isotope"] = 2 if atom.symbol == "D" else 3
        else:
            atoms.append(atom)
        annotations.append(entry)
    part = Molecule("component", "", atoms, remapped, metadata={"atom_properties": annotations})
    if Chem is None:
        # A missing canonicalizer keeps independent components separate.
        return "unresolved:" + sha256(json.dumps(indices).encode()).hexdigest()
    graph = _rdkit_mol_from_molecule(part)
    for atom in graph.GetAtoms():
        atom.SetNoImplicit(True)
    return "bond-graph:" + Chem.MolToSmiles(graph, canonical=True, isomericSmiles=True)


def component_role_rows(mol: Molecule) -> tuple[ComponentRoleRow, ...]:
    from molecule_editor.crystal.figure_state import display_instance_ids
    from molecule_editor.crystal.display_connectivity import connected_components

    records = mol.metadata.get("crystal_instances") or []
    groups = mol.metadata.get("crystal_component_ids")
    signature = (id(mol.atoms), id(mol.bonds), geometry_revision(mol), len(mol.atoms), len(mol.bonds), id(records), id(groups))
    cached = mol.metadata.get("_crystal_component_role_rows_cache")
    if cached is not None and cached[0] == signature:
        return cached[1]
    ids = display_instance_ids(mol)
    if not isinstance(groups, (tuple, list)) or len(groups) != len(mol.atoms):
        groups = connected_components(len(mol.atoms), mol.bonds)
    grouped: dict[int, list[int]] = {}
    for index, component in enumerate(groups):
        grouped.setdefault(int(component), []).append(index)
    component_bonds: dict[int, list[Bond]] = {}
    for bond in mol.bonds:
        if 0 <= bond.i < len(groups) and 0 <= bond.j < len(groups) and groups[bond.i] == groups[bond.j]:
            component_bonds.setdefault(int(groups[bond.i]), []).append(bond)
    rows = []
    signatures: dict[tuple, str] = {}
    for component, indices in sorted(grouped.items()):
        selected = [records[i] for i in indices if i < len(records)]
        sites = tuple(sorted({record["site_index"] for record in selected if type(record.get("site_index")) is int}))
        mapping = {old: new for new, old in enumerate(indices)}
        bonds = component_bonds.get(component, [])
        connectivity = tuple(sorted((min(mapping[b.i], mapping[b.j]), max(mapping[b.i], mapping[b.j]), b.order) for b in bonds))
        fingerprint_key = (sites or tuple(indices), tuple((mol.atoms[i].symbol, mol.atoms[i].charge) for i in indices), connectivity)
        if fingerprint_key not in signatures:
            signatures[fingerprint_key] = _component_signature(mol, indices, bonds)
        counts = Counter(mol.atoms[i].symbol for i in indices)
        elements = sorted(counts, key=lambda element: (element != "C", element != "H", element))
        formula = "".join(element + (str(counts[element]) if counts[element] != 1 else "") for element in elements)
        occupancy = [value for i in indices if (value := _occupancy_value(mol, records, i)) is not None]
        rows.append(ComponentRoleRow(component, tuple(indices), tuple(ids[i] for i in indices if ids[i]), sites,
                                     formula, signatures[fingerprint_key], min(occupancy) if occupancy else None,
                                     max(occupancy) if occupancy else None))
    result = tuple(rows)
    mol.metadata["_crystal_component_role_rows_cache"] = (signature, result)
    return result


def assign_component_role(mol: Molecule, state: dict, component_id: int, *, role: str,
                          scope: str = "independent_molecule", label: str = "", visible: bool = True,
                          style: str | None = None, color: list[int] | None = None) -> dict:
    if role not in ROLE_NAMES or scope not in ROLE_SCOPES:
        raise ValueError("Unknown crystal component role or scope.")
    row = next((item for item in component_role_rows(mol) if item.component_id == component_id), None)
    if row is None or not row.instances:
        raise ValueError("The selected complete molecular component has no resolved display identities.")
    if scope == "chemical_component" and row.chemical_signature.startswith("unresolved:"):
        raise ValueError("Chemical component matching requires the RDKit canonicalizer. Choose an independent or displayed molecule.")
    assignment = {
        "scope": scope, "instances": list(row.instances), "chemical_signature": row.chemical_signature,
        "role": role, "label": label.strip() or row.formula, "visible": bool(visible),
        "source": "user_assigned", "identity_basis": "stored_element_and_bond_graph",
    }
    if style:
        from molecule_editor.crystal.figure_state import FIGURE_STYLES

        if style not in FIGURE_STYLES:
            raise ValueError("Unknown component representation.")
        assignment["style"] = style
    if color is not None:
        if len(color) != 3 or any(type(part) is not int or not 0 <= part <= 255 for part in color):
            raise ValueError("Component colors require three byte values.")
        assignment["color"] = list(color)
    updated = deepcopy(state)
    assignments = updated.setdefault("component_roles", [])
    assignments[:] = [item for item in assignments if not (item.get("scope") == scope and item.get("instances") == assignment["instances"])]
    assignments.append(assignment)
    return updated


def _source_sites(instances: list[str]) -> set[int]:
    sites = set()
    for ident in instances:
        try:
            parts = json.loads(ident)
            if len(parts) == 5 and type(parts[2]) is int:
                sites.add(parts[2])
        except (ValueError, TypeError):
            continue
    return sites


def _occupancy_value(mol: Molecule, records: list[dict], index: int) -> float | None:
    if index >= len(records):
        return None
    record = records[index]
    crystal = mol.metadata.get("crystal_structure")
    sites = getattr(crystal, "sites_asym", ())
    site_index = record.get("site_index")
    if type(site_index) is int and 0 <= site_index < len(sites):
        raw = sites[site_index].raw_tags.get("_atom_site_occupancy")
        if raw is not None and str(raw).strip() in {"?", "."}:
            return None
    value = record.get("occupancy")
    return float(value) if isinstance(value, (int, float)) and isfinite(value) else None


def apply_component_role_rules(mol: Molecule, state: dict, visible: set[int]) -> tuple[set[int], dict[int, dict]]:
    """Return role-filtered indices and styles inherited before atom overrides."""
    assignments = state.get("component_roles") or []
    occupancy = state.get("occupancy_filter") or {}
    if not assignments and not occupancy:
        return visible, {}
    eligible = set(visible)
    inherited: dict[int, dict] = {}
    if assignments:
        rows = component_role_rows(mol)
        effective = effective_component_roles(mol, state, rows=rows)
        for row in rows:
            settings = effective.get(row.component_id, {})
            if not settings.get("visible", True):
                eligible.difference_update(row.indices)
            for index in row.indices:
                inherited[index] = {key: settings[key] for key in ("style", "color", "size", "opacity") if key in settings}
    if occupancy:
        low, high = float(occupancy.get("minimum", 0)), float(occupancy.get("maximum", 1))
        if not isfinite(low) or not isfinite(high) or not 0 <= low <= high <= 1:
            raise ValueError("Occupancy display limits must satisfy 0 ≤ minimum ≤ maximum ≤ 1.")
        records = mol.metadata.get("crystal_instances") or []
        keep_unknown = bool(occupancy.get("include_unknown", True))
        for index in tuple(eligible):
            value = _occupancy_value(mol, records, index)
            known = value is not None
            if (known and not low <= float(value) <= high) or (not known and not keep_unknown):
                eligible.discard(index)
    return eligible, inherited


def effective_component_roles(mol: Molecule, state: dict, *, rows=None) -> dict[int, dict]:
    """Resolve user role decisions onto the current displayed molecular components."""
    rows = component_role_rows(mol) if rows is None else rows
    role_settings = state.get("role_styles") or {}
    assignments = state.get("component_roles") or []
    ordered = sorted(assignments, key=lambda item: ROLE_SCOPES.index(item["scope"]) if item.get("scope") in ROLE_SCOPES else -1, reverse=True)
    effective: dict[int, dict] = {}
    for assignment in ordered:
        scope = assignment.get("scope")
        instances = set(assignment.get("instances") or ())
        sites = _source_sites(list(instances))
        for row in rows:
            matches = ((scope == "displayed_molecule" and bool(instances.intersection(row.instances)))
                       or (scope == "independent_molecule" and sites and sites == set(row.source_sites))
                       or (scope == "chemical_component" and not row.chemical_signature.startswith("unresolved:")
                           and row.chemical_signature == assignment.get("chemical_signature")))
            if matches:
                effective.setdefault(row.component_id, {}).update({"formula": row.formula, "indices": row.indices,
                                                                  **role_settings.get(assignment.get("role"), {}), **assignment})
    return effective
