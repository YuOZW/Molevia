from __future__ import annotations

import pytest

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.workflow_context_menu import action_ids, workflow_context_actions_for_molecule
from molecule_editor.workflow import WorkflowState
from tests.qt_test_utils import make_qt_app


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


def _ids(mol: Molecule) -> tuple[str, ...]:
    return action_ids(workflow_context_actions_for_molecule(mol))


def test_builder_context_menu_has_direct_builder_actions_for_editable_molecule() -> None:
    mol = _mol("editable")
    actions = workflow_context_actions_for_molecule(mol)

    assert _ids(mol) == (
        "edit_atom",
        "edit_bond",
        "edit_hydrogens",
        "quick_clean",
        "calculation_setup",
    )
    assert {action.workflow for action in actions} == {WorkflowState.BUILDER}
    assert all(action.direct_geometry_edit for action in actions[:4])


def test_read_only_log_context_menu_has_no_direct_edit_actions() -> None:
    log = annotate_document_kind(
        _mol("calc", path="calc.log", source_format="gaussian_log", read_only=True),
        DocumentKind.CALCULATION,
    )
    actions = workflow_context_actions_for_molecule(log)
    ids = action_ids(actions)

    assert ids == (
        "create_editable_copy",
        "show_result_summary",
        "create_corresponding_input",
    )
    assert not any(action.direct_geometry_edit for action in actions)
    assert "edit_atom" not in ids
    assert "edit_bond" not in ids
    assert "quick_clean" not in ids


def test_editable_molecule_style_context_menu_is_copy_only_when_locked() -> None:
    locked = _mol("locked", path="locked.mol", source_format="mol", read_only=True)

    actions = workflow_context_actions_for_molecule(locked)

    assert action_ids(actions) == ("create_editable_copy",)
    assert not any(action.direct_geometry_edit for action in actions)


def test_input_setup_context_menu_uses_input_actions() -> None:
    gaussian_input = _mol("input", path="input.gjf", source_format="gaussian_input")

    assert _ids(gaussian_input) == (
        "edit_calculation_settings",
        "input_preview",
        "save_input",
        "create_editable_copy",
    )


def test_crystal_context_menu_uses_crystal_actions() -> None:
    crystal = annotate_document_kind(_mol("crystal", path="crystal.cif", source_format="cif"), DocumentKind.CRYSTAL)

    assert _ids(crystal) == (
        "create_editable_copy",
        "show_packing",
        "show_contacts",
        "cif_diagnostics",
    )


def test_trajectory_context_menu_uses_trajectory_actions() -> None:
    trajectory = _mol(
        "traj",
        path="traj.xyz",
        source_format="xyz",
        read_only=True,
        metadata={"multi_structure_document": True, "multi_structure_count": 3, "frame_count": 3},
    )

    assert _ids(trajectory) == (
        "create_editable_copy",
        "play_animation",
    )


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def test_main_window_builds_qt_menu_with_workflow_action_properties(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        log = annotate_document_kind(
            _mol("calc", path="calc.log", source_format="gaussian_log", read_only=True),
            DocumentKind.CALCULATION,
        )
        menu = win._build_workflow_context_menu_for_molecule(log)
        ids = [action.property("workflow_context_action_id") for action in menu.actions() if not action.isSeparator()]

        assert ids == [
            "create_editable_copy",
            "show_result_summary",
            "create_corresponding_input",
        ]
        assert all(not action.property("direct_geometry_edit") for action in menu.actions() if not action.isSeparator())
    finally:
        win.close()
