from __future__ import annotations

"""Conservative fragment-attachment preview helpers."""

from copy import deepcopy
from dataclasses import dataclass
import math

from molecule_editor.core.fragment_attach import FragmentAttachOptions, attach_fragment_to_atom
from molecule_editor.core.fragment_templates import FragmentTemplate
from molecule_editor.core.models import Molecule
from molecule_editor.core.valence_rules import choose_terminal_hydrogen_for_replacement


@dataclass(frozen=True)
class FragmentAttachmentTarget:
    """Explicit target selection for fragment attachment previews.

    ``kind='atom'`` is the normal substituent workflow.  ``kind='bond'`` stores
    the selected bond identity so UI code can show that a bond was targeted;
    the conservative 1.1.73 attach engine still previews placement from the
    first endpoint until bond-centered insertion is implemented later.
    """

    kind: str
    atom_index: int | None = None
    bond_index: int | None = None
    bond_atom_indices: tuple[int, int] | None = None

    @classmethod
    def from_atom(cls, atom_index: int) -> "FragmentAttachmentTarget":
        return cls("atom", atom_index=int(atom_index))

    @classmethod
    def from_bond(cls, bond_index: int, atom_indices: tuple[int, int]) -> "FragmentAttachmentTarget":
        i, j = atom_indices
        return cls("bond", atom_index=int(i), bond_index=int(bond_index), bond_atom_indices=(int(i), int(j)))

    def resolve_atom_index(self, mol: Molecule) -> int:
        if self.kind == "atom":
            if self.atom_index is None:
                raise ValueError("atom target requires atom_index")
            target = int(self.atom_index)
        elif self.kind == "bond":
            if self.atom_index is not None:
                target = int(self.atom_index)
            elif self.bond_index is not None:
                bond = mol.bonds[int(self.bond_index)]
                target = int(bond.i)
            elif self.bond_atom_indices:
                target = int(self.bond_atom_indices[0])
            else:
                raise ValueError("bond target requires bond_index or bond_atom_indices")
        else:
            raise ValueError(f"unsupported fragment attachment target kind: {self.kind}")
        if target < 0 or target >= len(mol.atoms):
            raise IndexError(target)
        return target


@dataclass(frozen=True)
class FragmentAttachmentPreview:
    target_atom_index: int
    template_id: str
    template_name: str
    target_leaving_atom_index: int | None
    removed_target_h_count: int
    added_atom_count: int
    predicted_new_bond_count: int
    collision_atom_indices: tuple[int, ...]
    message: str
    target_kind: str = "atom"
    target_bond_index: int | None = None
    target_bond_atom_indices: tuple[int, int] | None = None
    template_anchor_atom_index: int = 0
    template_leaving_atom_indices: tuple[int, ...] = ()
    direction_reversed: bool = False
    valence_warnings: tuple[str, ...] = ()
    new_atom_indices: tuple[int, ...] = ()
    new_bond_indices: tuple[int, ...] = ()

    @property
    def has_collisions(self) -> bool:
        return bool(self.collision_atom_indices)

    @property
    def has_warnings(self) -> bool:
        return bool(self.collision_atom_indices or self.valence_warnings)


def _collision_candidates(mol: Molecule, target: int, leaving: int | None, *, collision_cutoff: float) -> tuple[int, ...]:
    collisions: list[int] = []
    target_pos = mol.atoms[target].pos()
    for i, atom in enumerate(mol.atoms):
        if i in {target, leaving}:
            continue
        dist = math.dist(target_pos, atom.pos())
        if dist < float(collision_cutoff):
            collisions.append(i)
    return tuple(collisions)


def preview_fragment_attachment(
    mol: Molecule,
    atom_index: int,
    template: FragmentTemplate,
    options: FragmentAttachOptions | None = None,
    *,
    collision_cutoff: float = 0.75,
) -> FragmentAttachmentPreview:
    return preview_fragment_attachment_for_target(
        mol,
        FragmentAttachmentTarget.from_atom(atom_index),
        template,
        options,
        collision_cutoff=collision_cutoff,
    )


def preview_fragment_attachment_for_target(
    mol: Molecule,
    target: FragmentAttachmentTarget,
    template: FragmentTemplate,
    options: FragmentAttachOptions | None = None,
    *,
    collision_cutoff: float = 0.75,
) -> FragmentAttachmentPreview:
    opts = options or FragmentAttachOptions()
    target_atom = target.resolve_atom_index(mol)
    leaving = opts.target_leaving_atom_index
    if leaving is None and opts.replace_target_hydrogen:
        leaving = choose_terminal_hydrogen_for_replacement(mol, target_atom)
    added = max(0, len(template.atoms) - len(template.leaving_atom_indices))
    new_bonds = 1 + sum(
        1
        for bond in template.bonds
        if bond.i not in template.leaving_atom_indices and bond.j not in template.leaving_atom_indices
    )
    collisions = _collision_candidates(mol, target_atom, leaving, collision_cutoff=collision_cutoff)

    valence_warnings: tuple[str, ...] = ()
    new_atom_indices: tuple[int, ...] = ()
    new_bond_indices: tuple[int, ...] = ()
    try:
        clone = deepcopy(mol)
        preview_opts = FragmentAttachOptions(
            replace_target_hydrogen=opts.replace_target_hydrogen,
            target_leaving_atom_index=opts.target_leaving_atom_index,
            optimize_orientation=opts.optimize_orientation,
            mark_modified=False,
            reverse_orientation=opts.reverse_orientation,
            clean_after_attach=False,
            reject_invalid_valence=False,
        )
        result = attach_fragment_to_atom(clone, target_atom, template, preview_opts)
        valence_warnings = result.warnings
        new_atom_indices = result.new_atom_indices
        new_bond_indices = result.new_bond_indices
    except Exception as exc:
        valence_warnings = (str(exc),)

    message = f"{template.name}: add {added} atom(s), remove {1 if leaving is not None else 0} target H"
    if opts.reverse_orientation:
        message += "; direction reversed"
    if collisions:
        message += f"; possible clash near atom(s) {', '.join(str(i + 1) for i in collisions)}"
    if valence_warnings:
        message += "; valence warning"
    return FragmentAttachmentPreview(
        target_atom_index=target_atom,
        template_id=template.template_id,
        template_name=template.name,
        target_leaving_atom_index=leaving,
        removed_target_h_count=1 if leaving is not None else 0,
        added_atom_count=added,
        predicted_new_bond_count=new_bonds,
        collision_atom_indices=collisions,
        message=message,
        target_kind=target.kind,
        target_bond_index=target.bond_index,
        target_bond_atom_indices=target.bond_atom_indices,
        template_anchor_atom_index=int(template.anchor_atom_index),
        template_leaving_atom_indices=tuple(int(i) for i in template.leaving_atom_indices),
        direction_reversed=bool(opts.reverse_orientation),
        valence_warnings=valence_warnings,
        new_atom_indices=new_atom_indices,
        new_bond_indices=new_bond_indices,
    )
