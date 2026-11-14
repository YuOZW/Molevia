from __future__ import annotations

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.workflow_context_menu import (
    EDITABLE_COPY_ACTION_ID,
    EDITABLE_COPY_ACTION_TEXT,
    canonical_workflow_action_id,
    workflow_context_actions_for_molecule,
)


def _mol(
    name: str,
    *,
    path: str = "water.xyz",
    source_format: str = "xyz",
    read_only: bool = False,
    metadata: dict | None = None,
) -> Molecule:
    return Molecule(
        name=name,
        path=path,
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.96)],
        bonds=[Bond(0, 1, 1)],
        source_format=source_format,
        read_only=read_only,
        metadata=dict(metadata or {}),
    )


def _copy_actions(mol: Molecule):
    return [
        action
        for action in workflow_context_actions_for_molecule(mol)
        if canonical_workflow_action_id(action.action_id) == EDITABLE_COPY_ACTION_ID
    ]


def test_result_viewer_context_menu_uses_single_canonical_editable_copy_action() -> None:
    log = annotate_document_kind(
        _mol("calc", path="calc.log", source_format="gaussian_log", read_only=True),
        DocumentKind.CALCULATION,
    )

    actions = workflow_context_actions_for_molecule(log)
    ids = [action.action_id for action in actions]
    texts = [action.text for action in actions]

    assert ids.count(EDITABLE_COPY_ACTION_ID) == 1
    assert "extract_step" not in ids
    assert "このステップを抽出" not in texts
    assert _copy_actions(log)[0].text == EDITABLE_COPY_ACTION_TEXT


def test_input_crystal_and_trajectory_copy_actions_use_same_visible_label() -> None:
    input_mol = _mol("input", path="input.gjf", source_format="gaussian_input")
    crystal = annotate_document_kind(_mol("crystal", path="crystal.cif", source_format="cif"), DocumentKind.CRYSTAL)
    trajectory = _mol(
        "traj",
        path="traj.xyz",
        source_format="xyz",
        read_only=True,
        metadata={"multi_structure_document": True, "multi_structure_count": 3, "frame_count": 3},
    )

    for mol in (input_mol, crystal, trajectory):
        copy_actions = _copy_actions(mol)
        assert len(copy_actions) == 1
        assert copy_actions[0].action_id == EDITABLE_COPY_ACTION_ID
        assert copy_actions[0].text == EDITABLE_COPY_ACTION_TEXT

    trajectory_texts = [action.text for action in workflow_context_actions_for_molecule(trajectory)]
    assert "フレーム抽出" not in trajectory_texts
    assert "選択フレームから編集用コピー" not in trajectory_texts


def test_legacy_copy_action_ids_are_still_canonicalized_for_internal_callers() -> None:
    for legacy_id in ("input_editable_copy", "extract_step", "extract_frame", "selected_frame_editable_copy"):
        assert canonical_workflow_action_id(legacy_id) == EDITABLE_COPY_ACTION_ID
