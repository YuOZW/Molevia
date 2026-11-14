from __future__ import annotations

from PySide6 import QtWidgets
import pytest

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Molecule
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
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.96)],
        source_format=source_format,
        read_only=read_only,
        metadata=dict(metadata or {}),
    )


def _headers(win) -> list[str]:  # noqa: ANN001
    return [button.text() for button in win.tool_area_widget.findChildren(QtWidgets.QToolButton)]


def _workflow_container(win) -> QtWidgets.QWidget:  # noqa: ANN001
    container = win.tool_area_widget.findChild(QtWidgets.QWidget, "workflow_tools_container")
    assert container is not None
    return container


def _tool_section(win, key: str):  # noqa: ANN001
    return win.tool_area_widget.findChild(QtWidgets.QWidget, f"toolSection_{key}")


def test_common_left_region_is_preserved_for_all_workflows(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        assert win.left_vertical_splitter.indexOf(win.tree) == 0
        assert win.left_vertical_splitter.indexOf(win.structure_scope_widget) == 1
        assert win.left_vertical_splitter.indexOf(win.view_camera_policy_widget) == 2
        assert win.left_vertical_splitter.indexOf(win.tool_scroll) == 3
    finally:
        win.close()


def test_builder_workflow_shows_builder_tools(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        win._add_molecule(_mol("editable"), activate=True)
        qt_app.processEvents()

        assert win.current_workflow_state is WorkflowState.BUILDER
        assert _workflow_container(win).property("workflow_state") == WorkflowState.BUILDER.value
        assert _tool_section(win, "workflow.builder") is not None
        assert "構造編集" in _headers(win)
        assert _tool_section(win, "workflow.result_viewer") is None
    finally:
        win.close()


def test_result_viewer_workflow_hides_builder_tools(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        result = annotate_document_kind(_mol("calc", path="calc.log", source_format="gaussian_log"), DocumentKind.CALCULATION)
        win._add_molecule(result, activate=True)
        qt_app.processEvents()

        assert win.current_workflow_state is WorkflowState.RESULT_VIEWER
        assert _workflow_container(win).property("workflow_state") == WorkflowState.RESULT_VIEWER.value
        assert _tool_section(win, "workflow.result_viewer") is not None
        assert "構造編集" not in _headers(win)
        assert _tool_section(win, "workflow.builder") is None
    finally:
        win.close()


def test_crystal_workflow_shows_crystal_tools(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        crystal = annotate_document_kind(_mol("crystal", path="crystal.cif", source_format="cif"), DocumentKind.CRYSTAL)
        win._add_molecule(crystal, activate=True)
        qt_app.processEvents()

        assert win.current_workflow_state is WorkflowState.CRYSTAL_VIEWER
        assert _workflow_container(win).property("workflow_state") == WorkflowState.CRYSTAL_VIEWER.value
        assert _tool_section(win, "workflow.crystal_viewer") is not None
        assert "結晶表示設定" in _headers(win)
    finally:
        win.close()


def test_trajectory_workflow_shows_trajectory_tools(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        trajectory = _mol(
            "traj frame",
            path="traj.xyz",
            source_format="xyz",
            read_only=True,
            metadata={"multi_structure_document": True, "multi_structure_count": 2, "frame_count": 2},
        )
        win._add_molecule(trajectory, activate=True)
        qt_app.processEvents()

        assert win.current_workflow_state is WorkflowState.TRAJECTORY_VIEWER
        assert _workflow_container(win).property("workflow_state") == WorkflowState.TRAJECTORY_VIEWER.value
        assert _tool_section(win, "workflow.trajectory_viewer") is not None
        assert "構造編集" not in _headers(win)
        assert _tool_section(win, "workflow.builder") is None
    finally:
        win.close()


def test_input_setup_workflow_shows_minimal_input_tools(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        gaussian_input = _mol("input", path="input.gjf", source_format="gaussian_input")
        win._add_molecule(gaussian_input, activate=True)
        qt_app.processEvents()

        assert win.current_workflow_state is WorkflowState.INPUT_SETUP
        assert _workflow_container(win).property("workflow_state") == WorkflowState.INPUT_SETUP.value
        assert _tool_section(win, "workflow.input_setup") is not None
        assert _tool_section(win, "workflow.builder") is None
    finally:
        win.close()
