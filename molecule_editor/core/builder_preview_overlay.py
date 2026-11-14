from __future__ import annotations

"""Preview overlay plans for fragment attachment.

The objects in this module are deliberately VTK-free.  ``MoleculeView`` can
turn them into translucent atoms/bonds, while tests can verify the planned
geometry without a GUI stack.
"""

from copy import deepcopy
from dataclasses import dataclass

from molecule_editor.core.fragment_attach import FragmentAttachOptions, attach_fragment_to_atom
from molecule_editor.core.fragment_library import FragmentLibrary
from molecule_editor.core.fragment_preview import FragmentAttachmentPreview, FragmentAttachmentTarget, preview_fragment_attachment_for_target
from molecule_editor.core.fragment_templates import FragmentTemplate
from molecule_editor.core.models import Molecule


@dataclass(frozen=True)
class PreviewAtomRecord:
    index: int
    symbol: str
    x: float
    y: float
    z: float
    role: str = "added"


@dataclass(frozen=True)
class PreviewBondRecord:
    i: int
    j: int
    order: int = 1
    role: str = "added"


@dataclass(frozen=True)
class FragmentPreviewOverlayPlan:
    template_id: str
    template_name: str
    target_atom_index: int
    atoms: tuple[PreviewAtomRecord, ...] = ()
    bonds: tuple[PreviewBondRecord, ...] = ()
    removed_atom_indices: tuple[int, ...] = ()
    collision_atom_indices: tuple[int, ...] = ()
    message: str = ""
    direction_reversed: bool = False
    valence_warnings: tuple[str, ...] = ()
    target_kind: str = "atom"
    target_bond_index: int | None = None
    target_bond_atom_indices: tuple[int, int] | None = None

    @property
    def added_atom_count(self) -> int:
        return sum(1 for atom in self.atoms if atom.role == "added")

    @property
    def removed_atom_count(self) -> int:
        return sum(1 for atom in self.atoms if atom.role == "removed")

    @property
    def has_warning(self) -> bool:
        return bool(self.collision_atom_indices or self.valence_warnings)


def make_fragment_preview_overlay_plan(
    mol: Molecule,
    atom_index: int,
    template: FragmentTemplate,
    options: FragmentAttachOptions | None = None,
) -> FragmentPreviewOverlayPlan:
    return make_fragment_preview_overlay_plan_for_target(mol, FragmentAttachmentTarget.from_atom(atom_index), template, options)


def make_fragment_preview_overlay_plan_for_target(
    mol: Molecule,
    target: FragmentAttachmentTarget,
    template: FragmentTemplate,
    options: FragmentAttachOptions | None = None,
) -> FragmentPreviewOverlayPlan:
    opts = options or FragmentAttachOptions(mark_modified=False)
    if opts.mark_modified:
        opts = FragmentAttachOptions(
            replace_target_hydrogen=opts.replace_target_hydrogen,
            target_leaving_atom_index=opts.target_leaving_atom_index,
            optimize_orientation=opts.optimize_orientation,
            mark_modified=False,
            reverse_orientation=opts.reverse_orientation,
            clean_after_attach=opts.clean_after_attach,
            clean_strength=opts.clean_strength,
            reject_invalid_valence=opts.reject_invalid_valence,
        )
    target_atom_index = target.resolve_atom_index(mol)
    preview: FragmentAttachmentPreview = preview_fragment_attachment_for_target(mol, target, template, opts)
    clone = deepcopy(mol)
    result = attach_fragment_to_atom(clone, target_atom_index, template, opts)
    added_atom_records = tuple(
        PreviewAtomRecord(
            index=int(idx),
            symbol=clone.atoms[int(idx)].symbol,
            x=float(clone.atoms[int(idx)].x),
            y=float(clone.atoms[int(idx)].y),
            z=float(clone.atoms[int(idx)].z),
            role="added",
        )
        for idx in result.new_atom_indices
        if 0 <= int(idx) < len(clone.atoms)
    )
    removed_atom_records = tuple(
        PreviewAtomRecord(
            index=int(idx),
            symbol=mol.atoms[int(idx)].symbol,
            x=float(mol.atoms[int(idx)].x),
            y=float(mol.atoms[int(idx)].y),
            z=float(mol.atoms[int(idx)].z),
            role="removed",
        )
        for idx in result.removed_atom_indices
        if 0 <= int(idx) < len(mol.atoms)
    )
    new_bond_set = {int(i) for i in result.new_bond_indices}
    bond_records = tuple(
        PreviewBondRecord(int(clone.bonds[i].i), int(clone.bonds[i].j), int(clone.bonds[i].order), role="added")
        for i in sorted(new_bond_set)
        if 0 <= i < len(clone.bonds)
    )
    return FragmentPreviewOverlayPlan(
        template_id=template.template_id,
        template_name=template.name,
        target_atom_index=target_atom_index,
        atoms=added_atom_records + removed_atom_records,
        bonds=bond_records,
        removed_atom_indices=tuple(int(i) for i in result.removed_atom_indices),
        collision_atom_indices=preview.collision_atom_indices,
        message=preview.message,
        direction_reversed=bool(opts.reverse_orientation),
        valence_warnings=preview.valence_warnings,
        target_kind=preview.target_kind,
        target_bond_index=preview.target_bond_index,
        target_bond_atom_indices=preview.target_bond_atom_indices,
    )


def make_fragment_preview_overlay_plan_by_id(
    mol: Molecule,
    atom_index: int,
    template_id: str,
    *,
    library: FragmentLibrary | None = None,
    options: FragmentAttachOptions | None = None,
) -> FragmentPreviewOverlayPlan:
    lib = library or FragmentLibrary()
    return make_fragment_preview_overlay_plan(mol, atom_index, lib.get(template_id), options)
