from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple

from molecule_editor.core.models import Atom, Bond, Molecule


AtomSnapshot = Tuple[str, float, float, float, float]
BondSnapshot = Tuple[int, int, int]
ChemMetadataSnapshot = Dict[str, Any]
Snapshot = Tuple[List[AtomSnapshot], List[BondSnapshot]] | Tuple[List[AtomSnapshot], List[BondSnapshot], ChemMetadataSnapshot]

CHEM_METADATA_KEYS = ("atom_properties", "bond_properties", "chem_annotations")


def _chem_metadata_snapshot(mol: Molecule) -> ChemMetadataSnapshot:
    metadata = mol.metadata if isinstance(mol.metadata, dict) else {}
    return {key: deepcopy(metadata[key]) if key in metadata else None for key in CHEM_METADATA_KEYS}


def make_snapshot(mol: Molecule, *, include_annotations: bool = False) -> Snapshot:
    """Return an undo/redo snapshot for molecular edits.

    Structures without bond provenance retain the historical geometry-only
    tuple. Known per-bond sources use the optional snapshot dictionary so
    coordinate edits and Undo retain them. GUI property editing can request
    ``include_annotations=True`` so atom/bond metadata such as formal charge,
    isotope, radical count, aromatic, dative, weak, and frozen flags undo/redo
    together with atom identities and bonds.  The snapshot never stores view
    state, parsed result data, cube grids, VTK actors, or arbitrary metadata.
    """

    atoms = [(str(a.symbol), float(a.x), float(a.y), float(a.z), float(a.charge)) for a in mol.atoms]
    bonds = [(int(b.i), int(b.j), int(b.order)) for b in mol.bonds]
    extra = _chem_metadata_snapshot(mol) if include_annotations else {}
    provenance = [bond.provenance for bond in mol.bonds]
    if any(value is not None for value in provenance):
        extra["_bond_provenance"] = provenance
    if extra:
        return atoms, bonds, extra
    return atoms, bonds


def current_matches_snapshot(mol: Molecule, snap: Snapshot) -> bool:
    """Return whether the current molecule data matches ``snap`` without allocating a new snapshot.

    This is used on live-edit and builder hot paths where only a boolean
    changed/no-change decision is needed.  It preserves the exact comparison
    semantics of ``snapshots_equal(make_snapshot(mol), snap)`` while avoiding
    construction of temporary atom/bond snapshot lists for common no-op checks.
    """

    atoms, bonds = snap[0], snap[1]
    if len(mol.atoms) != len(atoms) or len(mol.bonds) != len(bonds):
        return False
    for atom, atom_snap in zip(mol.atoms, atoms):
        sym, x, y, z, charge = atom_snap
        if (str(atom.symbol), float(atom.x), float(atom.y), float(atom.z), float(atom.charge)) != (str(sym), float(x), float(y), float(z), float(charge)):
            return False
    for bond, bond_snap in zip(mol.bonds, bonds):
        i, j, order = bond_snap
        if (int(bond.i), int(bond.j), int(bond.order)) != (int(i), int(j), int(order)):
            return False
    if len(snap) >= 3 and isinstance(snap[2], dict):
        if "_bond_provenance" in snap[2] and [bond.provenance for bond in mol.bonds] != snap[2]["_bond_provenance"]:
            return False
        current_metadata = _chem_metadata_snapshot(mol)
        return all(current_metadata[key] == snap[2][key] for key in CHEM_METADATA_KEYS if key in snap[2])
    return True


def current_differs_from_snapshot(mol: Molecule, snap: Snapshot) -> bool:
    """Inverse of ``current_matches_snapshot`` for readability on edit paths."""

    return not current_matches_snapshot(mol, snap)


def restore_snapshot_data(mol: Molecule, snap: Snapshot, *, mark_modified: bool = True) -> None:
    """Restore atom, bond, and optional chemistry metadata without rendering."""

    atoms, bonds = snap[0], snap[1]
    mol.atoms = [Atom(sym, x, y, z, charge) for sym, x, y, z, charge in atoms]
    mol.bonds = [Bond(i, j, order) for i, j, order in bonds]
    if len(snap) >= 3 and isinstance(snap[2], dict):
        if not isinstance(mol.metadata, dict):
            mol.metadata = {}
        for key in CHEM_METADATA_KEYS:
            if key not in snap[2]:
                continue
            value = snap[2].get(key, None)
            if value is None:
                mol.metadata.pop(key, None)
            else:
                mol.metadata[key] = deepcopy(value)
        provenance = snap[2].get("_bond_provenance")
        if isinstance(provenance, (list, tuple)) and len(provenance) == len(mol.bonds):
            for bond, source in zip(mol.bonds, provenance):
                bond.provenance = source
    mol.modified = bool(mark_modified)
    from molecule_editor.core.geometry_stats import mark_molecule_geometry_changed

    mark_molecule_geometry_changed(mol)


def snapshots_equal(left: Snapshot, right: Snapshot) -> bool:
    """Compare two snapshots using exact values.

    Molevia's edit snapshots are produced from current in-memory float values;
    exact comparison is therefore appropriate for detecting whether an operation
    restored the original state or produced any real geometry change.
    """

    return left == right


@dataclass
class GeometryEditHistory:
    """Small per-molecule undo/redo store for geometry snapshots.

    The GUI owns rendering and action-state updates, but the snapshot stack
    mechanics live here so future editing surfaces can share one convention:
    one committed user operation pushes exactly one undo snapshot and clears the
    redo stack.
    """

    undo: Dict[int, List[Snapshot]] = field(default_factory=dict)
    redo: Dict[int, List[Snapshot]] = field(default_factory=dict)

    def clear(self) -> None:
        self.undo.clear()
        self.redo.clear()

    def reset_for(self, mol: Molecule) -> None:
        key = id(mol)
        self.undo[key] = []
        self.redo[key] = []

    def push_undo(self, mol: Molecule, snapshot: Snapshot | None = None) -> None:
        key = id(mol)
        self.undo.setdefault(key, []).append(snapshot if snapshot is not None else make_snapshot(mol))
        self.redo.setdefault(key, []).clear()

    def pop_undo(self, mol: Molecule) -> Snapshot | None:
        stack = self.undo.setdefault(id(mol), [])
        return stack.pop() if stack else None

    def push_redo(self, mol: Molecule, snapshot: Snapshot | None = None) -> None:
        self.redo.setdefault(id(mol), []).append(snapshot if snapshot is not None else make_snapshot(mol))

    def pop_redo(self, mol: Molecule) -> Snapshot | None:
        stack = self.redo.setdefault(id(mol), [])
        return stack.pop() if stack else None

    def undo_available(self, mol: Molecule | None) -> bool:
        return bool(mol is not None and self.undo.get(id(mol), []))

    def redo_available(self, mol: Molecule | None) -> bool:
        return bool(mol is not None and self.redo.get(id(mol), []))
