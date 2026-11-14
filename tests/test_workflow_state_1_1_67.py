from __future__ import annotations

import pytest

from molecule_editor.core.documents import DocumentKind, annotate_document_kind, clone_as_editable_molecule
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.workflow import WorkflowState, workflow_state_for_molecule
from tests.qt_test_utils import make_qt_app


def _mol(name: str, *, path: str = "", source_format: str = "xyz", read_only: bool = False, metadata: dict | None = None) -> Molecule:
    return Molecule(
        name=name,
        path=path,
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.96)],
        source_format=source_format,
        read_only=read_only,
        metadata=dict(metadata or {}),
    )


def test_workflow_state_for_empty_selection() -> None:
    assert workflow_state_for_molecule(None) is WorkflowState.EMPTY


@pytest.mark.parametrize(
    ("source_format", "path"),
    [
        ("xyz", "water.xyz"),
        ("mol", "water.mol"),
        ("pdb", "water.pdb"),
    ],
)
def test_workflow_state_for_single_editable_structures_is_builder(source_format: str, path: str) -> None:
    mol = _mol(path, path=path, source_format=source_format, read_only=False)
    assert workflow_state_for_molecule(mol) is WorkflowState.BUILDER


@pytest.mark.parametrize(
    ("source_format", "path"),
    [
        ("gaussian_input", "water.gjf"),
        ("gaussian_input", "water.com"),
        ("xyz", "manual.gjf"),
    ],
)
def test_workflow_state_for_gaussian_input_is_input_setup(source_format: str, path: str) -> None:
    mol = _mol(path, path=path, source_format=source_format, read_only=False)
    assert workflow_state_for_molecule(mol) is WorkflowState.INPUT_SETUP


@pytest.mark.parametrize(
    ("source_format", "path"),
    [
        ("gaussian_log", "calc.log"),
        ("psi4_output", "calc.out"),
        ("gaussian_fchk", "calc.fchk"),
        ("cube", "density.cube"),
    ],
)
def test_workflow_state_for_calculation_results_is_result_viewer(source_format: str, path: str) -> None:
    mol = _mol(path, path=path, source_format=source_format, read_only=True)
    annotate_document_kind(mol)
    assert workflow_state_for_molecule(mol) is WorkflowState.RESULT_VIEWER


def test_workflow_state_for_cif_is_crystal_viewer() -> None:
    mol = _mol("crystal", path="crystal.cif", source_format="cif", read_only=True)
    annotate_document_kind(mol)
    assert workflow_state_for_molecule(mol) is WorkflowState.CRYSTAL_VIEWER


@pytest.mark.parametrize("source_format", ["xyz", "sdf"])
def test_workflow_state_for_multistructure_xyz_sdf_is_trajectory_viewer(source_format: str) -> None:
    mol = _mol(
        f"trajectory.{source_format}",
        path=f"trajectory.{source_format}",
        source_format=source_format,
        read_only=True,
        metadata={"multi_structure_document": True, "multi_structure_count": 2},
    )
    assert workflow_state_for_molecule(mol) is WorkflowState.TRAJECTORY_VIEWER


def test_workflow_state_for_editable_copy_from_read_only_result_is_builder() -> None:
    locked = annotate_document_kind(_mol("calc", path="calc.log", source_format="gaussian_log", read_only=True), DocumentKind.CALCULATION)
    editable = clone_as_editable_molecule(locked)
    assert editable.read_only is False
    assert workflow_state_for_molecule(editable) is WorkflowState.BUILDER


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def test_main_window_updates_workflow_state_and_status_bar(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        assert win.current_workflow_state is WorkflowState.EMPTY

        editable = _mol("editable", path="editable.xyz", source_format="xyz", read_only=False)
        win._add_molecule(editable, activate=True)
        qt_app.processEvents()
        assert win.current_workflow_state is WorkflowState.BUILDER
        assert "Workflow: BUILDER" in win.statusBar().currentMessage()

        gaussian_input = _mol("input", path="input.gjf", source_format="gaussian_input", read_only=False)
        win._add_molecule(gaussian_input, activate=True)
        qt_app.processEvents()
        assert win.current_workflow_state is WorkflowState.INPUT_SETUP
        assert "Workflow: INPUT_SETUP" in win.statusBar().currentMessage()
    finally:
        win.close()
