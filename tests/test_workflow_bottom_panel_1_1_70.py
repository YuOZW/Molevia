from __future__ import annotations

import pytest

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.workflow import WorkflowState
from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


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
        atoms=[
            Atom("O", 0.0, 0.0, 0.0),
            Atom("H", 0.0, 0.0, 0.96),
            Atom("H", 0.92, 0.0, -0.28),
        ],
        bonds=[Bond(0, 1, 1), Bond(0, 2, 1)],
        source_format=source_format,
        read_only=read_only,
        metadata=dict(metadata or {}),
    )


def test_workflow_bottom_panel_is_not_constructed(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        qt_app.processEvents()
        assert not hasattr(win, "workflow_bottom_panel")
        assert win.findChild(object, "workflow_bottom_panel") is None
    finally:
        win.close()


@pytest.mark.parametrize(
    ("mol", "expected_state"),
    [
        (_mol("editable"), WorkflowState.BUILDER),
        (
            _mol(
                "input",
                path="input.gjf",
                source_format="gaussian_input",
                metadata={"gaussian_route": "#p opt b3lyp/6-31g(d)"},
            ),
            WorkflowState.INPUT_SETUP,
        ),
        (
            annotate_document_kind(
                _mol(
                    "calc",
                    path="calc.log",
                    source_format="gaussian_log",
                    read_only=True,
                    metadata={"calculation_result": {"program_id": "gaussian"}},
                ),
                DocumentKind.CALCULATION,
            ),
            WorkflowState.RESULT_VIEWER,
        ),
        (
            annotate_document_kind(
                _mol("crystal", path="crystal.cif", source_format="cif", read_only=True),
                DocumentKind.CRYSTAL,
            ),
            WorkflowState.CRYSTAL_VIEWER,
        ),
        (
            _mol(
                "traj frame",
                path="traj.xyz",
                source_format="xyz",
                read_only=True,
                metadata={"multi_structure_document": True, "multi_structure_count": 3, "frame_count": 3},
            ),
            WorkflowState.TRAJECTORY_VIEWER,
        ),
    ],
)
def test_workflow_state_still_tracks_loaded_molecule_without_bottom_panel(qt_app, mol: Molecule, expected_state: WorkflowState) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        win._add_molecule(mol, activate=True)
        qt_app.processEvents()
        assert getattr(win, "current_workflow_state", None) is expected_state
        assert not hasattr(win, "workflow_bottom_panel")
    finally:
        win.close()
