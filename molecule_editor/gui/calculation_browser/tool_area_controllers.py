from __future__ import annotations

"""Controller dispatch boundary for calculation-browser tool-view sections.

The heavy widget-building functions still live on ``CalculationBrowserToolAreaMixin``
for compatibility, but this module provides an explicit controller layer so the
main update method no longer owns the workflow/schema dispatch table.  The layer
is intentionally small and dependency-light: it records which logical controller
is used, then calls the existing builder method.  Future refactors can move each
builder body into a dedicated controller without changing ``_update_tool_area``.
"""

from dataclasses import dataclass
from typing import Any, Optional, Protocol

from PySide6 import QtWidgets

from molecule_editor.workflow import WorkflowState


class ToolAreaOwner(Protocol):
    def _add_crystal_viewer_workflow_sections(self, mol: Any) -> None: ...
    def _add_overlay_tool_sections(self, mol: Any) -> None: ...
    def _add_result_viewer_workflow_sections(self, mol: Any, kind: str, item: QtWidgets.QTreeWidgetItem) -> None: ...
    def _add_input_setup_tool_sections(self, mol: Any | None) -> None: ...
    def _add_trajectory_viewer_tool_sections(self, mol: Any | None) -> None: ...
    def _add_builder_workflow_sections(self, mol: Any | None) -> None: ...
    def _is_overlay_molecule(self, mol: Any) -> bool: ...
    def _tool_view_span(self, name: str, **metadata: Any): ...
    def _tool_view_event(self, name: str, **metadata: Any) -> None: ...
    def _tool_view_count(self, metric: str, amount: int = 1, **metadata: Any) -> None: ...


@dataclass(frozen=True)
class ToolAreaBuildContext:
    item: Optional[QtWidgets.QTreeWidgetItem]
    mol: Any | None
    state: WorkflowState
    kind: str


@dataclass(frozen=True)
class ToolAreaSectionController:
    key: str
    title: str
    builder_name: str

    def build(self, owner: ToolAreaOwner, context: ToolAreaBuildContext) -> None:
        builder = getattr(owner, self.builder_name)
        with owner._tool_view_span(
            f"gui.tool_view.controller.{self.key}",
            controller_key=self.key,
            controller_title=self.title,
            workflow_state=context.state.value,
            tree_kind=context.kind,
        ):
            owner._tool_view_count(
                "controller_dispatch",
                controller_key=self.key,
                workflow_state=context.state.value,
                tree_kind=context.kind,
            )
            owner._tool_view_event(
                "gui.tool_view.controller.dispatch",
                controller_key=self.key,
                controller_title=self.title,
                workflow_state=context.state.value,
                tree_kind=context.kind,
                builder_name=self.builder_name,
            )
            if self.builder_name == "_add_result_viewer_workflow_sections":
                builder(context.mol, context.kind, context.item)
            else:
                builder(context.mol)


_CONTROLLER_BY_KEY: dict[str, ToolAreaSectionController] = {
    "crystal_viewer": ToolAreaSectionController("crystal_viewer", "Crystal viewer", "_add_crystal_viewer_workflow_sections"),
    "overlay": ToolAreaSectionController("overlay", "Overlay", "_add_overlay_tool_sections"),
    "result_viewer": ToolAreaSectionController("result_viewer", "Result viewer", "_add_result_viewer_workflow_sections"),
    "input_setup": ToolAreaSectionController("input_setup", "Input setup", "_add_input_setup_tool_sections"),
    "trajectory_viewer": ToolAreaSectionController("trajectory_viewer", "Trajectory viewer", "_add_trajectory_viewer_tool_sections"),
    "builder": ToolAreaSectionController("builder", "Builder/default", "_add_builder_workflow_sections"),
}


def tool_area_controller_keys() -> tuple[str, ...]:
    return tuple(_CONTROLLER_BY_KEY)


def select_tool_area_controller(owner: ToolAreaOwner, context: ToolAreaBuildContext) -> ToolAreaSectionController:
    mol = context.mol
    if context.state is WorkflowState.CRYSTAL_VIEWER and mol is not None:
        return _CONTROLLER_BY_KEY["crystal_viewer"]
    if mol is not None:
        try:
            if bool(owner._is_overlay_molecule(mol)):
                return _CONTROLLER_BY_KEY["overlay"]
        except Exception:
            pass
    if context.state is WorkflowState.RESULT_VIEWER and mol is not None:
        return _CONTROLLER_BY_KEY["result_viewer"]
    if context.state is WorkflowState.INPUT_SETUP:
        return _CONTROLLER_BY_KEY["input_setup"]
    if context.state is WorkflowState.TRAJECTORY_VIEWER:
        return _CONTROLLER_BY_KEY["trajectory_viewer"]
    return _CONTROLLER_BY_KEY["builder"]


def dispatch_tool_area_sections(owner: ToolAreaOwner, context: ToolAreaBuildContext) -> str:
    controller = select_tool_area_controller(owner, context)
    controller.build(owner, context)
    return controller.key
