from __future__ import annotations

"""Workflow-aware context-menu action descriptions.

The functions in this module are GUI-neutral so tests can validate Molevia's
right-click policy without opening modal menus.  Qt wiring lives in the main
window mixins and consumes the stable ``action_id`` values defined here.
"""

from dataclasses import dataclass
from typing import Iterable, Optional

from molecule_editor.core.documents import capabilities_for_molecule
from molecule_editor.core.models import Molecule
from molecule_editor.workflow import WorkflowState, workflow_state_for_molecule


@dataclass(frozen=True)
class WorkflowContextAction:
    action_id: str
    text: str
    workflow: WorkflowState
    group: str = "workflow"
    enabled: bool = True
    tooltip: str = ""
    direct_geometry_edit: bool = False


def _action(
    action_id: str,
    text: str,
    workflow: WorkflowState,
    *,
    group: str = "workflow",
    enabled: bool = True,
    tooltip: str = "",
    direct_geometry_edit: bool = False,
) -> WorkflowContextAction:
    return WorkflowContextAction(
        action_id=action_id,
        text=text,
        workflow=workflow,
        group=group,
        enabled=bool(enabled),
        tooltip=tooltip,
        direct_geometry_edit=bool(direct_geometry_edit),
    )



EDITABLE_COPY_ACTION_ID = "create_editable_copy"
EDITABLE_COPY_ACTION_TEXT = "構造編集用コピーを作成"
_EDITABLE_COPY_ACTION_ALIASES = frozenset(
    {
        EDITABLE_COPY_ACTION_ID,
        "input_editable_copy",
        "extract_step",
        "extract_frame",
        "selected_frame_editable_copy",
    }
)


def canonical_workflow_action_id(action_id: str) -> str:
    """Return the canonical id for legacy workflow context-menu actions."""

    text = str(action_id or "")
    if text in _EDITABLE_COPY_ACTION_ALIASES:
        return EDITABLE_COPY_ACTION_ID
    return text


def is_editable_copy_action_id(action_id: str) -> bool:
    """Return whether ``action_id`` represents the editable-copy action."""

    return canonical_workflow_action_id(action_id) == EDITABLE_COPY_ACTION_ID


def _editable_copy_action(
    workflow: WorkflowState,
    *,
    enabled: bool = True,
    tooltip: str = "",
) -> WorkflowContextAction:
    return _action(
        EDITABLE_COPY_ACTION_ID,
        EDITABLE_COPY_ACTION_TEXT,
        workflow,
        group="copy",
        enabled=enabled,
        tooltip=tooltip,
    )

def workflow_context_actions_for_molecule(mol: Optional[Molecule]) -> tuple[WorkflowContextAction, ...]:
    """Return workflow-specific actions appropriate for ``mol``.

    Read-only calculation, crystal, and trajectory documents never expose direct
    geometry-edit actions.  They expose explicit copy/extract actions instead.
    """

    state = workflow_state_for_molecule(mol)
    caps = capabilities_for_molecule(mol)
    if mol is None or state is WorkflowState.EMPTY:
        return ()

    if state is WorkflowState.BUILDER:
        editable = bool(caps.geometry_editable)
        if not editable:
            return (
                _editable_copy_action(
                    state,
                    enabled=bool(caps.has_molecule),
                    tooltip="read-only 構造から編集可能な通常分子を作成します。",
                ),
            )
        return (
            _action("edit_atom", "原子編集...", state, group="edit", direct_geometry_edit=True),
            _action("edit_bond", "結合編集...", state, group="edit", direct_geometry_edit=True),
            _action("edit_hydrogens", "H追加/削除", state, group="edit", direct_geometry_edit=True),
            _action("quick_clean", "quick clean", state, group="edit", direct_geometry_edit=True),
            _action("calculation_setup", "計算をセットアップ...", state, group="calculation"),
        )

    if state is WorkflowState.INPUT_SETUP:
        return (
            _action("edit_calculation_settings", "計算条件を編集...", state, group="input"),
            _action("input_preview", "input preview", state, group="input"),
            _action("save_input", "input 保存", state, group="input", enabled=bool(caps.can_save_as)),
            _editable_copy_action(state),
        )

    if state is WorkflowState.RESULT_VIEWER:
        return (
            _editable_copy_action(state),
            _action("show_result_summary", "結果サマリーを表示", state, group="result"),
            _action("create_corresponding_input", "対応する入力を作成", state, group="input"),
        )

    if state is WorkflowState.CRYSTAL_VIEWER:
        return (
            _editable_copy_action(state),
            _action("show_packing", "packing 表示", state, group="crystal"),
            _action("show_contacts", "contact 表示", state, group="crystal"),
            _action("cif_diagnostics", "CIF 診断", state, group="crystal"),
        )

    if state is WorkflowState.TRAJECTORY_VIEWER:
        return (
            _editable_copy_action(state),
            _action("play_animation", "アニメーション再生", state, group="trajectory"),
        )

    return ()


def action_ids(actions: Iterable[WorkflowContextAction]) -> tuple[str, ...]:
    """Return stable action ids for tests and diagnostics."""

    return tuple(action.action_id for action in actions)
