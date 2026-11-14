from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

from molecule_editor.core.chem_annotations import ensure_annotations, load_annotations, store_annotations
from molecule_editor.core.edit_history import GeometryEditHistory, Snapshot, make_snapshot, restore_snapshot_data
from molecule_editor.core.fragment_templates import FragmentTemplate
from molecule_editor.core.models import Atom, Bond, Molecule, normalize_bond_order
from molecule_editor.core.valence_rules import bond_order_sum, choose_terminal_hydrogen_for_replacement, compatible_bond_order, standard_valence, valence_rule_for_symbol
from molecule_editor.core.performance import perf_event, perf_span


@dataclass(frozen=True)
class FragmentAttachOptions:
    replace_target_hydrogen: bool = True
    target_leaving_atom_index: int | None = None
    optimize_orientation: bool = True
    mark_modified: bool = True
    reverse_orientation: bool = False
    clean_after_attach: bool = False
    clean_strength: str = "weak"
    reject_invalid_valence: bool = False


@dataclass(frozen=True)
class FragmentAttachResult:
    changed: bool
    new_atom_indices: tuple[int, ...] = ()
    new_bond_indices: tuple[int, ...] = ()
    removed_atom_indices: tuple[int, ...] = ()
    anchor_atom_index: int = -1
    message: str = ""
    warnings: tuple[str, ...] = ()
    target_leaving_atom_index: int | None = None
    template_leaving_atom_indices: tuple[int, ...] = ()
    direction_reversed: bool = False
    clean_attempted: bool = False
    clean_success: bool | None = None



def fragment_valence_warnings(mol: Molecule, atom_indices: Iterable[int]) -> tuple[str, ...]:
    """Return conservative valence warnings for edited atom indices.

    This helper is intentionally warning-oriented rather than a full chemistry
    validator.  Transition metals and elements without a normal main-group rule
    are skipped so coordination chemistry is not blocked by organic defaults.
    """

    warnings: list[str] = []
    for raw in sorted({int(i) for i in atom_indices}):
        if raw < 0 or raw >= len(mol.atoms):
            continue
        atom = mol.atoms[raw]
        rule = valence_rule_for_symbol(atom.symbol)
        if not rule.allowed_valences:
            continue
        try:
            target = max(int(v) for v in rule.allowed_valences)
        except Exception:
            target = int(standard_valence(atom.symbol))
        if target <= 0:
            continue
        total = float(bond_order_sum(mol, raw))
        if total > float(target) + 1.0e-6:
            warnings.append(f"atom {raw + 1} {atom.symbol} valence {total:g} exceeds allowed maximum {target}")
    return tuple(warnings)

def _unit(vec: np.ndarray, fallback: np.ndarray | None = None) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm > 1.0e-12:
        return vec / norm
    if fallback is not None:
        return _unit(fallback)
    return np.array([1.0, 0.0, 0.0], dtype=float)


def _rotation_matrix_from_vectors(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    a = _unit(source)
    b = _unit(target)
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c > 1.0 - 1.0e-12:
        return np.eye(3)
    if c < -1.0 + 1.0e-12:
        # 180° rotation around any perpendicular axis.
        axis = _unit(np.cross(a, np.array([0.0, 0.0, 1.0])), np.array([0.0, 1.0, 0.0]))
        return _axis_angle_matrix(axis, np.pi)
    s = float(np.linalg.norm(v))
    vx = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
    return np.eye(3) + vx + vx @ vx * ((1.0 - c) / max(s * s, 1.0e-12))


def _axis_angle_matrix(axis: np.ndarray, angle: float) -> np.ndarray:
    axis = _unit(axis)
    x, y, z = axis
    c = float(np.cos(angle))
    s = float(np.sin(angle))
    C = 1.0 - c
    return np.array(
        [
            [c + x * x * C, x * y * C - z * s, x * z * C + y * s],
            [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
            [z * x * C - y * s, z * y * C + x * s, c + z * z * C],
        ],
        dtype=float,
    )


def _remove_atoms(mol: Molecule, indices: Iterable[int]) -> dict[int, int]:
    remove = {int(i) for i in indices}
    old_to_new: dict[int, int] = {}
    new_atoms: list[Atom] = []
    for old_idx, atom in enumerate(mol.atoms):
        if old_idx in remove:
            continue
        old_to_new[old_idx] = len(new_atoms)
        new_atoms.append(atom)
    new_bonds: list[Bond] = []
    old_annotations = load_annotations(mol)
    new_bond_props = []
    for old_bond_idx, bond in enumerate(mol.bonds):
        if int(bond.i) in remove or int(bond.j) in remove:
            continue
        if int(bond.i) not in old_to_new or int(bond.j) not in old_to_new:
            continue
        new_bonds.append(Bond(old_to_new[int(bond.i)], old_to_new[int(bond.j)], int(bond.order)))
        if old_bond_idx < len(old_annotations.bonds):
            new_bond_props.append(old_annotations.bonds[old_bond_idx])
    old_annotations.atoms = [old_annotations.atoms[i] for i in range(len(old_annotations.atoms)) if i not in remove]
    old_annotations.bonds = new_bond_props
    mol.atoms = new_atoms
    mol.bonds = new_bonds
    store_annotations(mol, old_annotations)
    return old_to_new


def _bond_key(i: int, j: int) -> tuple[int, int]:
    return tuple(sorted((int(i), int(j))))


def _bond_key_set(mol: Molecule) -> set[tuple[int, int]]:
    return {_bond_key(int(bond.i), int(bond.j)) for bond in mol.bonds}


def _bond_exists(mol: Molecule, i: int, j: int, existing_bonds: set[tuple[int, int]] | None = None) -> bool:
    key = _bond_key(i, j)
    if existing_bonds is not None:
        return key in existing_bonds
    return any(_bond_key(int(bond.i), int(bond.j)) == key for bond in mol.bonds)



def _covalent_radius(symbol: str) -> float:
    radii = {
        "H": 0.31,
        "B": 0.84,
        "C": 0.76,
        "N": 0.71,
        "O": 0.66,
        "F": 0.57,
        "Si": 1.11,
        "P": 1.07,
        "S": 1.05,
        "Cl": 1.02,
        "Br": 1.20,
        "I": 1.39,
    }
    text = str(symbol or "").strip()
    return float(radii.get(text, 0.77))


def _attachment_bond_length(symbol_a: str, symbol_b: str, order: int = 1) -> float:
    factor = {1: 1.00, 2: 0.88, 3: 0.78, 4: 0.93}.get(normalize_bond_order(order), 1.00)
    return max(0.35, (_covalent_radius(symbol_a) + _covalent_radius(symbol_b)) * factor)

def _template_growth_vector(template: FragmentTemplate) -> np.ndarray:
    anchor = np.asarray(template.anchor_atom.to_atom().pos(), dtype=float)
    leaving = set(template.leaving_atom_indices)
    kept = [i for i in range(len(template.atoms)) if i != template.anchor_atom_index and i not in leaving]
    if kept:
        centroid = np.mean([np.asarray(template.atoms[i].to_atom().pos(), dtype=float) for i in kept], axis=0)
        return _unit(centroid - anchor)
    for idx in leaving:
        pos = np.asarray(template.atoms[idx].to_atom().pos(), dtype=float)
        return _unit(anchor - pos)
    return np.array([1.0, 0.0, 0.0], dtype=float)


def attach_fragment_to_atom(
    mol: Molecule,
    atom_index: int,
    template: FragmentTemplate,
    options: FragmentAttachOptions | None = None,
    *,
    original_snapshot: Snapshot | None = None,
) -> FragmentAttachResult:
    """Attach ``template`` to an existing atom, preserving the old model API.

    The engine removes one terminal H from the target atom and the template's
    configured leaving atoms, adds the remaining fragment atoms, then creates a
    bond between the target and fragment anchor.  It is deliberately conservative
    and does not rewrite existing atom indices except for removed terminal H.
    """

    opts = options or FragmentAttachOptions()
    template.validate()
    atom_index = int(atom_index)
    if atom_index < 0 or atom_index >= len(mol.atoms):
        raise IndexError(atom_index)

    original = original_snapshot if original_snapshot is not None else (make_snapshot(mol) if opts.reject_invalid_valence else None)
    ensure_annotations(mol)
    removed: list[int] = []
    target_pos_before = np.asarray(mol.atoms[atom_index].pos(), dtype=float)
    target_direction = np.array([1.0, 0.0, 0.0], dtype=float)

    if opts.replace_target_hydrogen:
        leaving = opts.target_leaving_atom_index
        if leaving is None:
            leaving = choose_terminal_hydrogen_for_replacement(mol, atom_index)
        if leaving is not None:
            leaving = int(leaving)
            if 0 <= leaving < len(mol.atoms) and mol.atoms[leaving].symbol.upper() == "H":
                target_direction = _unit(np.asarray(mol.atoms[leaving].pos(), dtype=float) - target_pos_before)
                removed.append(leaving)

    if opts.reverse_orientation:
        target_direction = -target_direction

    old_to_new = _remove_atoms(mol, removed) if removed else {i: i for i in range(len(mol.atoms))}
    atom_index = old_to_new.get(atom_index, atom_index)
    target_pos = np.asarray(mol.atoms[atom_index].pos(), dtype=float)

    leaving_template = set(int(i) for i in template.leaving_atom_indices)
    anchor = template.anchor_atom_index
    if anchor in leaving_template:
        raise ValueError("fragment anchor cannot be a leaving atom")

    anchor_pos = np.asarray(template.atoms[anchor].to_atom().pos(), dtype=float)
    order = compatible_bond_order(mol.atoms[atom_index].symbol, template.anchor_atom.symbol, template.attach_bond_order)
    attachment_length = _attachment_bond_length(mol.atoms[atom_index].symbol, template.anchor_atom.symbol, order)
    anchor_world_pos = target_pos + target_direction * attachment_length
    rotation = _rotation_matrix_from_vectors(_template_growth_vector(template), target_direction)

    template_molecule = template.to_molecule()
    template_annotations = load_annotations(template_molecule)
    template_to_mol: dict[int, int] = {}
    new_atoms: list[int] = []
    annotations = ensure_annotations(mol)
    with perf_span(
        "core.fragment_attach.add_atoms",
        template_id=template.template_id,
        template_atom_count=len(template.atoms),
        leaving_atom_count=len(leaving_template),
    ):
        for template_idx, frag_atom in enumerate(template.atoms):
            if template_idx in leaving_template:
                continue
            local = np.asarray(frag_atom.to_atom().pos(), dtype=float) - anchor_pos
            p = anchor_world_pos + rotation @ local
            new_idx = len(mol.atoms)
            mol.atoms.append(Atom(frag_atom.symbol, float(p[0]), float(p[1]), float(p[2]), frag_atom.charge))
            template_to_mol[template_idx] = new_idx
            new_atoms.append(new_idx)
            if template_idx < len(template_annotations.atoms):
                annotations.atoms.append(template_annotations.atoms[template_idx])
    store_annotations(mol, annotations)

    existing_bonds = _bond_key_set(mol)
    perf_event("core.fragment_attach.bond_index_built", bond_count=len(existing_bonds))
    new_bonds: list[int] = []
    if anchor in template_to_mol and not _bond_exists(mol, atom_index, template_to_mol[anchor], existing_bonds):
        a, b = _bond_key(atom_index, template_to_mol[anchor])
        mol.bonds.append(Bond(a, b, order))
        existing_bonds.add((a, b))
        new_bonds.append(len(mol.bonds) - 1)

    annotations = ensure_annotations(mol)
    # ensure_annotations padded one default bond prop for the newly added target-anchor bond.
    with perf_span("core.fragment_attach.add_bonds", template_id=template.template_id, template_bond_count=len(template.bonds)):
        for frag_bond_idx, frag_bond in enumerate(template.bonds):
            if frag_bond.i in leaving_template or frag_bond.j in leaving_template:
                continue
            if frag_bond.i not in template_to_mol or frag_bond.j not in template_to_mol:
                continue
            a, b = _bond_key(template_to_mol[frag_bond.i], template_to_mol[frag_bond.j])
            if (a, b) in existing_bonds:
                continue
            mol.bonds.append(Bond(a, b, frag_bond.order))
            existing_bonds.add((a, b))
            if frag_bond_idx < len(template_annotations.bonds):
                annotations.bonds.append(template_annotations.bonds[frag_bond_idx])
            new_bonds.append(len(mol.bonds) - 1)
    store_annotations(mol, annotations)

    warning_list = list(fragment_valence_warnings(mol, (atom_index, template_to_mol.get(anchor, -1))))
    if opts.reject_invalid_valence and warning_list:
        if original is not None:
            restore_snapshot_data(mol, original, mark_modified=False)
        raise ValueError("invalid valence after fragment attachment: " + "; ".join(warning_list))

    clean_attempted = False
    clean_success: bool | None = None
    if opts.clean_after_attach and new_atoms:
        clean_attempted = True
        try:
            from molecule_editor.core.geometry_cleaner import quick_clean_geometry

            mobile = {atom_index, *new_atoms}
            for bond in mol.bonds:
                if int(bond.i) in mobile or int(bond.j) in mobile:
                    mobile.add(int(bond.i))
                    mobile.add(int(bond.j))
            cleaned, report = quick_clean_geometry(mol, strength=opts.clean_strength, mobile_atom_indices=mobile, max_iterations=80)
            if report.success:
                for i, atom in enumerate(mol.atoms):
                    atom.set_pos(cleaned[i])
            else:
                warning_list.append(f"local clean did not converge: {report.message}")
            clean_success = bool(report.success)
        except Exception as exc:
            clean_success = False
            warning_list.append(f"local clean failed: {exc}")

    changed = bool(removed or new_atoms or new_bonds or clean_attempted)
    perf_event(
        "core.fragment_attach.changed_decision",
        changed=changed,
        removed_atom_count=len(removed),
        new_atom_count=len(new_atoms),
        new_bond_count=len(new_bonds),
        clean_attempted=clean_attempted,
    )
    if changed and opts.mark_modified:
        mol.modified = True
    return FragmentAttachResult(
        changed=changed,
        new_atom_indices=tuple(new_atoms),
        new_bond_indices=tuple(new_bonds),
        removed_atom_indices=tuple(sorted(removed)),
        anchor_atom_index=template_to_mol.get(anchor, -1),
        message=f"Attached {template.name}" if changed else "No geometry change",
        warnings=tuple(warning_list),
        target_leaving_atom_index=(int(removed[0]) if removed else None),
        template_leaving_atom_indices=tuple(sorted(leaving_template)),
        direction_reversed=bool(opts.reverse_orientation),
        clean_attempted=clean_attempted,
        clean_success=clean_success,
    )


def attach_fragment_with_history(
    mol: Molecule,
    atom_index: int,
    template: FragmentTemplate,
    history: GeometryEditHistory,
    options: FragmentAttachOptions | None = None,
) -> FragmentAttachResult:
    """Attach a fragment and push exactly one undo snapshot when changed."""

    before = make_snapshot(mol)
    with perf_span("core.fragment_attach.attach_with_history", template_id=template.template_id, atom_index=int(atom_index)):
        result = attach_fragment_to_atom(mol, atom_index, template, options, original_snapshot=before)
    if result.changed:
        history.push_undo(mol, before)
    return result
