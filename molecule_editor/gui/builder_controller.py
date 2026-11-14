from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from molecule_editor.core.builder_modes import BuilderMode, BuilderOperationIntent
from molecule_editor.core.chem_annotations import append_atom_properties, append_bond_properties, ensure_annotations, load_annotations, remove_atom_properties, store_annotations
from molecule_editor.core.documents import require_geometry_editable
from molecule_editor.core.edit_history import GeometryEditHistory, current_differs_from_snapshot, make_snapshot, restore_snapshot_data
from molecule_editor.core.fragment_attach import FragmentAttachOptions, FragmentAttachResult, attach_fragment_with_history
from molecule_editor.core.fragment_library import FragmentLibrary
from molecule_editor.core.fragment_preview import FragmentAttachmentPreview, FragmentAttachmentTarget, preview_fragment_attachment, preview_fragment_attachment_for_target
from molecule_editor.core.fragment_templates import FragmentTemplate
from molecule_editor.core.models import Atom, Bond, Molecule, normalize_bond_order
from molecule_editor.core.structure_editing import molecule_adjacency, valid_atom_indices


@dataclass
class BuilderController:
    """Small, testable controller for undo-safe builder core operations.

    The existing StructureBuilderDialog remains the production UI for now.  This
    controller is the migration point for palette/controller/context-menu split
    work, keeping chemical edits out of MainWindow and QWidget classes.
    """

    history: GeometryEditHistory
    on_changed: Callable[[Molecule], None] | None = None
    library: FragmentLibrary = field(default_factory=FragmentLibrary)

    def _notify(self, mol: Molecule, changed: bool) -> None:
        if changed and self.on_changed is not None:
            self.on_changed(mol)


    def undo(self, mol: Molecule) -> bool:
        """Undo one builder operation and keep redo state in the shared history.

        The controller-level undo/redo helpers are intentionally GUI-neutral so
        regression tests and future builder surfaces can verify that each
        committed operation remains a single undo unit.
        """

        snapshot = self.history.pop_undo(mol)
        if snapshot is None:
            return False
        self.history.push_redo(mol, make_snapshot(mol))
        restore_snapshot_data(mol, snapshot)
        self._notify(mol, True)
        return True

    def redo(self, mol: Molecule) -> bool:
        snapshot = self.history.pop_redo(mol)
        if snapshot is None:
            return False
        self.history.undo.setdefault(id(mol), []).append(make_snapshot(mol))
        restore_snapshot_data(mol, snapshot)
        self._notify(mol, True)
        return True

    def add_atom(
        self,
        mol: Molecule,
        element: str,
        *,
        anchor_atom_index: int | None = None,
        order: int = 1,
        position: tuple[float, float, float] | None = None,
        distance: float = 1.5,
    ) -> bool:
        """Add a new atom, optionally bonded to an existing anchor atom.

        This is the GUI-neutral core for the explicit 1.1.71 ``ADD_ATOM`` mode.
        It deliberately performs only a conservative placement; sophisticated
        preview/placement remains in the builder UI layer.  The mutation is one
        undoable operation and updates annotation arrays together with geometry.
        """

        require_geometry_editable(mol)
        symbol = str(element or "").strip()
        if not symbol:
            raise ValueError("element symbol is required")
        symbol = symbol[0].upper() + symbol[1:].lower()
        anchor: int | None = None
        if anchor_atom_index is not None:
            anchor = int(anchor_atom_index)
            if anchor < 0 or anchor >= len(mol.atoms):
                raise IndexError(anchor)
        normalized = normalize_bond_order(order)
        before = make_snapshot(mol)
        if position is not None:
            x, y, z = (float(position[0]), float(position[1]), float(position[2]))
        elif anchor is not None:
            base = mol.atoms[anchor]
            x, y, z = float(base.x) + float(distance), float(base.y), float(base.z)
        else:
            x = y = z = 0.0
        new_idx = len(mol.atoms)
        mol.atoms.append(Atom(symbol, x, y, z))
        append_atom_properties(mol)
        if anchor is not None:
            a, b = sorted((anchor, new_idx))
            mol.bonds.append(Bond(a, b, normalized))
            append_bond_properties(mol)
        changed = current_differs_from_snapshot(mol, before)
        if changed:
            self.history.push_undo(mol, before)
            mol.modified = True
        self._notify(mol, changed)
        return changed
    def attach_fragment(
        self,
        mol: Molecule,
        atom_index: int,
        template: FragmentTemplate,
        options: FragmentAttachOptions | None = None,
    ) -> FragmentAttachResult:
        require_geometry_editable(mol)
        result = attach_fragment_with_history(mol, atom_index, template, self.history, options)
        self._notify(mol, result.changed)
        return result

    def attach_fragment_by_id(
        self,
        mol: Molecule,
        atom_index: int,
        template_id: str,
        options: FragmentAttachOptions | None = None,
    ) -> FragmentAttachResult:
        return self.attach_fragment(mol, atom_index, self.library.get(template_id), options)

    def preview_fragment(self, mol: Molecule, atom_index: int, template_id: str) -> FragmentAttachmentPreview:
        require_geometry_editable(mol)
        return preview_fragment_attachment(mol, atom_index, self.library.get(template_id))

    def preview_fragment_target(
        self,
        mol: Molecule,
        target: FragmentAttachmentTarget,
        template_id: str,
        *,
        reverse_orientation: bool = False,
        replace_target_hydrogen: bool = True,
    ) -> FragmentAttachmentPreview:
        require_geometry_editable(mol)
        options = FragmentAttachOptions(
            replace_target_hydrogen=replace_target_hydrogen,
            reverse_orientation=reverse_orientation,
            mark_modified=False,
        )
        return preview_fragment_attachment_for_target(mol, target, self.library.get(template_id), options)

    def change_element(self, mol: Molecule, atom_index: int, element: str) -> bool:
        require_geometry_editable(mol)
        atom_index = int(atom_index)
        if atom_index < 0 or atom_index >= len(mol.atoms):
            raise IndexError(atom_index)
        symbol = str(element or "").strip()
        if not symbol:
            raise ValueError("element symbol is required")
        before = make_snapshot(mol)
        mol.atoms[atom_index].symbol = symbol[0].upper() + symbol[1:].lower()
        changed = current_differs_from_snapshot(mol, before)
        if changed:
            self.history.push_undo(mol, before)
            mol.modified = True
        self._notify(mol, changed)
        return changed

    def create_or_update_bond(self, mol: Molecule, i: int, j: int, order: int = 1) -> bool:
        require_geometry_editable(mol)
        indices = valid_atom_indices(mol, (i, j))
        if len(indices) != 2 or indices[0] == indices[1]:
            raise ValueError("create_or_update_bond requires two distinct atoms")
        a, b = sorted(indices)
        normalized = normalize_bond_order(order)
        before = make_snapshot(mol)
        for bond in mol.bonds:
            if sorted((int(bond.i), int(bond.j))) == [a, b]:
                bond.order = normalized
                break
        else:
            mol.bonds.append(Bond(a, b, normalized))
            append_bond_properties(mol)
        changed = current_differs_from_snapshot(mol, before)
        if changed:
            self.history.push_undo(mol, before)
            mol.modified = True
        self._notify(mol, changed)
        return changed

    def delete_atoms(self, mol: Molecule, atom_indices: tuple[int, ...]) -> bool:
        require_geometry_editable(mol)
        remove = set(valid_atom_indices(mol, atom_indices))
        if not remove:
            return False
        before = make_snapshot(mol)
        annotations = load_annotations(mol)
        old_to_new: dict[int, int] = {}
        new_atoms = []
        for old, atom in enumerate(mol.atoms):
            if old in remove:
                continue
            old_to_new[old] = len(new_atoms)
            new_atoms.append(atom)
        new_bonds = []
        new_bond_props = []
        for old_bond_idx, bond in enumerate(mol.bonds):
            if int(bond.i) in remove or int(bond.j) in remove:
                continue
            new_bonds.append(Bond(old_to_new[int(bond.i)], old_to_new[int(bond.j)], int(bond.order)))
            if old_bond_idx < len(annotations.bonds):
                new_bond_props.append(annotations.bonds[old_bond_idx])
        annotations.atoms = [props for i, props in enumerate(annotations.atoms) if i not in remove]
        annotations.bonds = new_bond_props
        mol.atoms = new_atoms
        mol.bonds = new_bonds
        store_annotations(mol, annotations)
        changed = current_differs_from_snapshot(mol, before)
        if changed:
            self.history.push_undo(mol, before)
            mol.modified = True
        self._notify(mol, changed)
        return changed

    def add_hydrogen(self, mol: Molecule, atom_index: int, distance: float = 1.09) -> bool:
        require_geometry_editable(mol)
        atom_index = int(atom_index)
        if atom_index < 0 or atom_index >= len(mol.atoms):
            raise IndexError(atom_index)
        before = make_snapshot(mol)
        base = mol.atoms[atom_index]
        # Conservative default: place the new H along +x.  A later 3D preview
        # controller can rotate this vector before committing.
        new_idx = len(mol.atoms)
        mol.atoms.append(Atom("H", float(base.x) + float(distance), float(base.y), float(base.z)))
        mol.bonds.append(Bond(min(atom_index, new_idx), max(atom_index, new_idx), 1))
        append_atom_properties(mol)
        append_bond_properties(mol)
        changed = current_differs_from_snapshot(mol, before)
        if changed:
            self.history.push_undo(mol, before)
            mol.modified = True
        self._notify(mol, changed)
        return changed

    def remove_hydrogen(self, mol: Molecule, atom_index: int) -> bool:
        require_geometry_editable(mol)
        atom_index = int(atom_index)
        if atom_index < 0 or atom_index >= len(mol.atoms):
            raise IndexError(atom_index)
        adj = molecule_adjacency(mol)
        hydrogens = [i for i in adj[atom_index] if mol.atoms[i].symbol.upper() == "H"]
        if not hydrogens:
            return False
        return self.delete_atoms(mol, (hydrogens[0],))

    def apply_intent(self, mol: Molecule, intent: BuilderOperationIntent) -> object:
        intent.validate()
        if intent.mode == BuilderMode.ADD_FRAGMENT:
            return self.attach_fragment_by_id(mol, intent.selected_atom_indices[0], intent.template_id)
        if intent.mode == BuilderMode.REPLACE_ATOM:
            # Replacement uses the same conservative attach engine initially;
            # the template's leaving atom and target H rules determine what is removed.
            return self.attach_fragment_by_id(mol, intent.selected_atom_indices[0], intent.template_id)
        if intent.mode == BuilderMode.CHANGE_ELEMENT:
            return self.change_element(mol, intent.selected_atom_indices[0], intent.element)
        if intent.mode == BuilderMode.CREATE_BOND:
            return self.create_or_update_bond(mol, intent.selected_atom_indices[0], intent.selected_atom_indices[1], intent.bond_order)
        if intent.mode == BuilderMode.DELETE_ATOM:
            return self.delete_atoms(mol, (intent.selected_atom_indices[0],))
        if intent.mode == BuilderMode.ADD_HYDROGEN:
            return self.add_hydrogen(mol, intent.selected_atom_indices[0])
        if intent.mode == BuilderMode.REMOVE_HYDROGEN:
            return self.remove_hydrogen(mol, intent.selected_atom_indices[0])
        raise NotImplementedError(f"Builder mode is not implemented in the core controller yet: {intent.mode.value}")
