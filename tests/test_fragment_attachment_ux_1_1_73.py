from __future__ import annotations

from copy import deepcopy

import pytest

from molecule_editor.core.builder_preview_overlay import make_fragment_preview_overlay_plan_by_id
from molecule_editor.core.edit_history import GeometryEditHistory, make_snapshot, restore_snapshot_data
from molecule_editor.core.fragment_attach import FragmentAttachOptions, attach_fragment_to_atom, attach_fragment_with_history
from molecule_editor.core.fragment_library import FragmentLibrary
from molecule_editor.core.fragment_preview import FragmentAttachmentTarget, preview_fragment_attachment_for_target
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.builder_controller import BuilderController


def methane() -> Molecule:
    return Molecule(
        "methane",
        "",
        [
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.09, 0.0, 0.0),
            Atom("H", -0.36, 1.03, 0.0),
            Atom("H", -0.36, -0.52, 0.89),
            Atom("H", -0.36, -0.52, -0.89),
        ],
        [Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)],
    )


def test_representative_fragments_attach_and_remove_leaving_h() -> None:
    lib = FragmentLibrary()
    for template_id in ("methyl", "phenyl", "hydroxy"):
        mol = methane()
        before_atoms = len(mol.atoms)
        result = attach_fragment_to_atom(mol, 0, lib.get(template_id))

        assert result.changed is True
        assert result.template_leaving_atom_indices
        assert result.removed_atom_indices == (1,)
        assert len(mol.atoms) == before_atoms - 1 + len(lib.get(template_id).atoms) - len(lib.get(template_id).leaving_atom_indices)
        assert result.anchor_atom_index >= 0
        assert any(0 in (bond.i, bond.j) and result.anchor_atom_index in (bond.i, bond.j) for bond in mol.bonds)


def test_preview_overlay_is_cancel_safe_and_marks_leaving_h() -> None:
    mol = methane()
    before = make_snapshot(mol)

    plan = make_fragment_preview_overlay_plan_by_id(mol, 0, "methyl")

    assert make_snapshot(mol) == before
    assert plan.added_atom_count >= 1
    assert plan.removed_atom_indices == (1,)
    assert any(atom.role == "removed" and atom.index == 1 for atom in plan.atoms)
    assert "Methyl" in plan.message


def test_reverse_attachment_direction_changes_preview_geometry() -> None:
    mol = methane()
    normal = make_fragment_preview_overlay_plan_by_id(mol, 0, "hydroxy")
    reversed_plan = make_fragment_preview_overlay_plan_by_id(
        mol,
        0,
        "hydroxy",
        options=FragmentAttachOptions(reverse_orientation=True, mark_modified=False),
    )

    assert normal.atoms
    assert reversed_plan.atoms
    assert normal.atoms[0].x != pytest.approx(reversed_plan.atoms[0].x)
    assert reversed_plan.direction_reversed is True


def test_preview_reports_explicit_atom_and_bond_targets() -> None:
    mol = methane()
    lib = FragmentLibrary()

    atom_preview = preview_fragment_attachment_for_target(mol, FragmentAttachmentTarget.from_atom(0), lib.get("methyl"))
    bond_preview = preview_fragment_attachment_for_target(mol, FragmentAttachmentTarget.from_bond(0, (0, 1)), lib.get("methyl"))

    assert atom_preview.target_kind == "atom"
    assert atom_preview.target_atom_index == 0
    assert bond_preview.target_kind == "bond"
    assert bond_preview.target_bond_index == 0
    assert bond_preview.target_bond_atom_indices == (0, 1)


def test_invalid_valence_is_rejected_without_mutation_when_requested() -> None:
    mol = Molecule(
        "full carbon",
        "",
        [Atom("C", 0, 0, 0), Atom("C", 1, 0, 0), Atom("C", -1, 0, 0), Atom("C", 0, 1, 0), Atom("C", 0, -1, 0)],
        [Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)],
    )
    before = make_snapshot(mol)
    lib = FragmentLibrary()

    preview = preview_fragment_attachment_for_target(mol, FragmentAttachmentTarget.from_atom(0), lib.get("methyl"), FragmentAttachOptions(replace_target_hydrogen=False))
    assert preview.valence_warnings

    with pytest.raises(ValueError, match="valence"):
        attach_fragment_to_atom(
            mol,
            0,
            lib.get("methyl"),
            FragmentAttachOptions(replace_target_hydrogen=False, reject_invalid_valence=True),
        )
    assert make_snapshot(mol) == before


def test_attach_with_clean_and_undo_is_single_history_unit() -> None:
    mol = methane()
    history = GeometryEditHistory()
    before = make_snapshot(mol)

    result = attach_fragment_with_history(
        mol,
        0,
        FragmentLibrary().get("phenyl"),
        history,
        FragmentAttachOptions(clean_after_attach=True, clean_strength="weak"),
    )

    assert result.changed is True
    assert result.clean_attempted is True
    assert len(history.undo[id(mol)]) == 1
    restore_snapshot_data(mol, history.pop_undo(mol))
    assert make_snapshot(mol) == before


def test_controller_can_preview_and_commit_reversed_fragment() -> None:
    mol = methane()
    controller = BuilderController(GeometryEditHistory())
    preview = controller.preview_fragment_target(mol, FragmentAttachmentTarget.from_atom(0), "hydroxy", reverse_orientation=True)
    assert preview.direction_reversed is True

    result = controller.attach_fragment_by_id(
        mol,
        0,
        "hydroxy",
        FragmentAttachOptions(reverse_orientation=True, clean_after_attach=False),
    )
    assert result.changed is True
    assert result.direction_reversed is True
