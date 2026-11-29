from __future__ import annotations

from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import json
from typing import Sequence

from molecule_editor.core.geometry_stats import geometry_revision
from molecule_editor.core.models import Molecule


FIGURE_STATE_KEY = "crystal_figure_state"
FIGURE_STYLES = ("Ball-and-stick", "Line", "CPK", "VDW", "Ellipsoid")
POLAR_DONORS = frozenset({"N", "O", "F", "S"})
CRYSTAL_LABEL_MODES = frozenset({"site", "selected", "metals", "contact_endpoints"})
_SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


@dataclass(frozen=True)
class FigurePresentation:
    visible: frozenset[int]
    styles: dict[int, str]
    colors: dict[int, tuple[int, int, int]]
    contacts: tuple[dict, ...] | None = None
    sizes: dict[int, float] = field(default_factory=dict)
    opacities: dict[int, float] = field(default_factory=dict)


def display_instance_ids(mol: Molecule) -> list[str | None]:
    records = mol.metadata.get("crystal_instances") or ()
    if len(records) != len(mol.atoms):
        return [None] * len(mol.atoms)
    crystal = mol.metadata.get("crystal_structure")
    provenance = getattr(crystal, "metadata", {})
    source = [provenance.get("cif_source_sha256"), provenance.get("data_block")]
    invalid = {issue.get("atom_index") for issue in mol.metadata.get("crystal_scene_issues") or ()
               if isinstance(issue, dict) and issue.get("code") == "unresolved_instance"}
    result: list[str | None] = []
    for index, record in enumerate(records):
        if index in invalid or not isinstance(record, dict):
            result.append(None)
            continue
        site = record.get("site_index")
        operation = record.get("symop_index")
        shift = record.get("cell_shift")
        if type(site) is not int or type(operation) is not int or not isinstance(shift, (list, tuple)) or len(shift) != 3 or any(type(value) is not int for value in shift):
            result.append(None)
            continue
        result.append(json.dumps([*source, site, operation, list(shift)], ensure_ascii=False, separators=(",", ":")))
    return result


def crystal_selection_indices(mol: Molecule, rule: dict, ids: list[str | None] | None = None) -> list[int]:
    if rule.get("kind") == "instances":
        chosen = set(rule.get("instances") or ())
        return [i for i, ident in enumerate(ids if ids is not None else display_instance_ids(mol)) if ident in chosen]
    field = rule.get("field")
    pattern = str(rule.get("pattern") or "").strip().casefold()
    if not pattern:
        return []
    if field == "index_range":
        start, separator, stop = pattern.partition("-")
        try:
            lo, hi = sorted((int(start), int(stop) if separator else int(start)))
        except ValueError as exc:
            raise ValueError("番号範囲は 1-5 の形式で入力してください。") from exc
        return list(range(max(0, lo - 1), min(hi, len(mol.atoms))))
    if field == "element":
        return [i for i, atom in enumerate(mol.atoms) if fnmatchcase(atom.symbol.casefold(), pattern)]
    if field in {"label", "component_id", "disorder_assembly", "disorder_group"}:
        records = mol.metadata.get("crystal_instances") or ()
        return [i for i, record in enumerate(records) if fnmatchcase(str(record.get(field, "")).casefold(), pattern)]
    return []


def is_crystal_label_mode(mode: object) -> bool:
    return isinstance(mode, str) and (mode in CRYSTAL_LABEL_MODES or mode.startswith("named:"))


def _hydrogen_indices(mol: Molecule) -> set[int]:
    return {index for index, atom in enumerate(mol.atoms) if atom.symbol in {"H", "D"}}


def _polar_hydrogens(mol: Molecule, h_indices: set[int]) -> set[int]:
    polar = set()
    for bond in mol.bonds:
        for hydrogen, donor in ((bond.i, bond.j), (bond.j, bond.i)):
            if hydrogen in h_indices and 0 <= donor < len(mol.atoms) and mol.atoms[donor].symbol in POLAR_DONORS:
                polar.add(hydrogen)
    return polar


def _disorder_indices(mol: Molecule, settings: dict) -> set[int]:
    from molecule_editor.crystal.disorder_adp_ui import build_disorder_visibility_plan

    records = mol.metadata.get("crystal_instances") or []
    if len(records) != len(mol.atoms):
        return set(range(len(mol.atoms)))
    return set(build_disorder_visibility_plan(records, settings).keep_indices)


def _contact_indices(row: dict) -> tuple[int, ...]:
    atoms = row.get("atoms") or row.get("line")
    if not atoms:
        atoms = [index for ring in row.get("rings", ()) for index in ring]
    return tuple(int(index) for index in atoms)


def analyze_crystal_figure_contacts(mol: Molecule, types, *, options=None) -> list[dict]:
    from molecule_editor.crystal.analysis import analyze_interactions

    return analyze_interactions(
        mol, include_hbonds="hbond" in types, include_short_contacts="short_contact" in types,
        include_halogen="halogen_bond" in types, include_pi="pi_pi" in types, include_ch_pi="ch_pi" in types,
        options=options, criteria=(mol.metadata.get(FIGURE_STATE_KEY) or {}).get("contact_criteria"),
    )


def _contact_cache_signature(mol: Molecule, types, criteria=None) -> tuple:
    revision = tuple(mol.metadata.get(key) for key in ("structure_revision", "geometry_revision", "edit_revision"))
    if criteria is None:
        criteria = (mol.metadata.get(FIGURE_STATE_KEY) or {}).get("contact_criteria")
    return (set(types), geometry_revision(mol), id(mol.metadata.get("crystal_structure")), len(mol.atoms), len(mol.bonds),
            revision, json.dumps(criteria or {}, sort_keys=True))


def cached_crystal_figure_contacts(mol: Molecule, types, *, criteria=None) -> list[dict] | None:
    cache = mol.metadata.get("_crystal_figure_contact_cache")
    if cache is not None and cache[0] is mol.atoms and cache[1] is mol.bonds and cache[2] == _contact_cache_signature(mol, types, criteria):
        return cache[3]
    return None


def cache_crystal_figure_contacts(mol: Molecule, types, rows: list[dict], *, criteria=None) -> None:
    mol.metadata["_crystal_figure_contact_cache"] = (mol.atoms, mol.bonds, _contact_cache_signature(mol, types, criteria), rows)


def _figure_contact_rows(mol: Molecule, state: dict, ids: list[str | None], eligible: set[int], hydrogens: set[int]) -> list[dict] | None:
    if "contact_types" not in state:
        return None
    types = set(state.get("contact_types") or ())
    confirmation = state.get("contact_sources")
    selected_ids = state.get("contact_ids")
    rows = cached_crystal_figure_contacts(mol, types)
    if rows is None:
        rows = analyze_crystal_figure_contacts(mol, types) if types - {"custom_contact"} else []
        cache_crystal_figure_contacts(mol, types, rows)
    if "custom_contact" in types:
        rows = [*rows, *(mol.metadata.get("crystal_custom_contacts") or ())]
    output = []
    for row in rows:
        if isinstance(confirmation, list) and row.get("source", "user_added") not in confirmation:
            continue
        indices = _contact_indices(row)
        if not indices or any(not 0 <= index < len(ids) or (index not in hydrogens and index not in eligible) for index in indices):
            continue
        if not row.get("contact_id"):
            row = dict(row)
            row["contact_id"] = json.dumps([row.get("type"), [ids[index] for index in indices]], ensure_ascii=False, separators=(",", ":"))
        if isinstance(selected_ids, list) and row["contact_id"] not in selected_ids:
            continue
        output.append(row)
    return output


def resolve_figure_presentation(mol: Molecule | None) -> FigurePresentation | None:
    """Resolve persistent and dynamic figure rules in original atom indices."""
    if mol is None:
        return None
    state = mol.metadata.get(FIGURE_STATE_KEY)
    if not isinstance(state, dict) or not state:
        return None

    instance_ids = display_instance_ids(mol)
    disorder = state.get("disorder")
    visible = _disorder_indices(mol, disorder) if isinstance(disorder, dict) else set(range(len(mol.atoms)))
    from molecule_editor.crystal.component_roles import apply_component_role_rules

    visible, role_settings = apply_component_role_rules(mol, state, visible)
    hydrogens = _hydrogen_indices(mol)
    hidden = set(state.get("hidden_instances") or ())
    visible.difference_update(index for index, ident in enumerate(instance_ids) if ident in hidden)
    subset = state.get("isolated_instances")
    if isinstance(subset, (list, tuple)):
        included = set(subset)
        visible.intersection_update(index for index, ident in enumerate(instance_ids) if ident in included)
    contacts = _figure_contact_rows(mol, state, instance_ids, visible, hydrogens)
    mode = state.get("hydrogen_mode", "all")
    if mode == "polar":
        shown_h = _polar_hydrogens(mol, hydrogens)
    elif mode == "displayed_contact_participants":
        shown_h = {index for row in contacts or () for index in _contact_indices(row) if index in hydrogens}
    elif mode in ("selected", "custom"):
        selected_h = set(state.get("selected_hydrogens") or ())
        shown_h = {index for index in hydrogens if instance_ids[index] in selected_h}
    else:
        shown_h = set() if mode == "none" else hydrogens.copy()
    keep_h = set(state.get("keep_hydrogens") or ())
    hide_h = set(state.get("hide_hydrogens") or ())
    shown_h.update(index for index in hydrogens if instance_ids[index] in keep_h)
    shown_h.difference_update(index for index in hydrogens if instance_ids[index] in hide_h)
    visible.difference_update(hydrogens - shown_h)

    styles: dict[int, str] = {}
    colors: dict[int, tuple[int, int, int]] = {}
    sizes: dict[int, float] = {}
    opacities: dict[int, float] = {}
    style_rules = state.get("styles") or {}
    color_rules = state.get("colors") or {}
    size_rules = state.get("sizes") or {}
    opacity_rules = state.get("opacities") or {}
    base_style = state.get("base_style")
    named_groups = state.get("named_selections") or {}
    named_settings: dict[int, dict] = {}
    for name, overrides in sorted((state.get("named_styles") or {}).items()):
        rule = named_groups.get(name)
        if isinstance(rule, dict) and isinstance(overrides, dict):
            for index in crystal_selection_indices(mol, rule, instance_ids):
                named_settings.setdefault(index, {}).update(overrides)
    for index in visible:
        ident = instance_ids[index]
        inherited = {**role_settings.get(index, {}), **named_settings.get(index, {})}
        style = style_rules.get(ident, inherited.get("style", base_style))
        if style in FIGURE_STYLES:
            styles[index] = style
        color = color_rules.get(ident, inherited.get("color"))
        if isinstance(color, (tuple, list)) and len(color) == 3 and all(type(c) is int and 0 <= c <= 255 for c in color):
            colors[index] = tuple(color)
        size = size_rules.get(ident, inherited.get("size"))
        if isinstance(size, (float, int)) and 0.10 <= size <= 3:
            sizes[index] = float(size)
        opacity = opacity_rules.get(ident, inherited.get("opacity"))
        if isinstance(opacity, (float, int)) and 0.05 <= opacity <= 1:
            opacities[index] = float(opacity)
    contacts = None if contacts is None else tuple(row for row in contacts if all(index in visible for index in _contact_indices(row)))
    return FigurePresentation(frozenset(visible), styles, colors, contacts=contacts, sizes=sizes, opacities=opacities)


def crystal_label_texts(mol: Molecule, state: dict, visible: frozenset[int], contacts=()) -> dict[int, str]:
    mode = state.get("label_mode")
    records = mol.metadata.get("crystal_instances") or []
    if not is_crystal_label_mode(mode) or len(records) != len(mol.atoms):
        return {}
    ids = display_instance_ids(mol)
    if mode == "site":
        chosen = visible - _hydrogen_indices(mol)
    elif mode == "selected":
        fixed = set(state.get("label_instances") or ())
        chosen = {i for i in visible if ids[i] in fixed}
    elif mode == "metals":
        from molecule_editor.crystal.cif_validation import _METALS

        chosen = {i for i in visible if mol.atoms[i].symbol in _METALS}
    elif mode == "contact_endpoints":
        chosen = set()
        for row in contacts or ():
            indices = _contact_indices(row)
            if indices:
                chosen.update((indices[0], indices[-1]))
    else:
        rule = (state.get("named_selections") or {}).get(mode.removeprefix("named:"), {})
        chosen = set(crystal_selection_indices(mol, rule, ids))
    overrides = state.get("label_texts") or {}
    result = {}
    for index in sorted(visible & chosen):
        record = records[index]
        label = overrides.get(ids[index], record.get("label", ""))
        if isinstance(label, str) and label:
            if state.get("label_symmetry") and ids[index] not in overrides and (record.get("symop_index") or any(record.get("cell_shift") or ())):
                code = str(record.get("symmetry_code") or "")
                if code:
                    label += f"⁽{code.translate(_SUPERSCRIPT)}⁾"
            result[index] = label
    return result


def build_crystal_measurement(mol: Molecule, indices: Sequence[int]) -> dict:
    import numpy as np

    from molecule_editor.core.measurements import angle_deg, dihedral_deg, distance

    indices = tuple(indices)
    if len(indices) not in (2, 3, 4) or len(set(indices)) != len(indices) or any(not 0 <= index < len(mol.atoms) for index in indices):
        raise ValueError("距離、角度、ねじれ角に対応する2〜4原子を順に選択してください。")
    ids = display_instance_ids(mol)
    if any(ids[index] is None for index in indices):
        raise ValueError("選択した原子の表示像を特定できません。")
    atoms = [mol.atoms[index] for index in indices]
    vectors = np.diff([atom.pos() for atom in atoms], axis=0)
    norms = np.linalg.norm(vectors, axis=1)
    value = None
    if np.all(np.isfinite(norms)) and np.all(norms > 1e-12):
        if len(atoms) < 4 or all(np.linalg.norm(np.cross(a, b)) > 1e-12 for a, b in zip(vectors[:-1] / norms[:-1, None], vectors[1:] / norms[1:, None])):
            value = {2: distance, 3: angle_deg, 4: dihedral_deg}[len(atoms)](*atoms)
    kind, unit, digits = {2: ("distance", "Å", 3), 3: ("angle", "°", 2), 4: ("torsion", "°", 2)}[len(atoms)]
    text = "未定義" if value is None else f"{value:.{digits}f} {unit}"
    return {"instances": [ids[index] for index in indices], "kind": kind, "value": value, "unit": unit, "digits": digits, "text": text}
