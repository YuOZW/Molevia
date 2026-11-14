from __future__ import annotations

"""Main-window bridge for Molevia workflow-state and builder-mode updates."""

from typing import Optional

from PySide6 import QtCore

from molecule_editor.core.builder_modes import BuilderMode, builder_mode_status_label
from molecule_editor.core.models import Molecule
from molecule_editor.workflow import WorkflowState, workflow_state_for_molecule, workflow_state_label


class MainWindowWorkflowMixin:
    """Keep active workflow state and explicit builder mode synchronized."""

    def _initialize_workflow_state(self) -> None:
        self.current_workflow_state = WorkflowState.EMPTY
        self.current_builder_mode = BuilderMode.SELECT
        self.setProperty("builder_mode", BuilderMode.SELECT.value)

    def _set_current_workflow_state(self, state: WorkflowState, *, announce: bool = True) -> None:
        previous = getattr(self, "current_workflow_state", None)
        self.current_workflow_state = state
        if state is not WorkflowState.BUILDER and getattr(self, "current_builder_mode", BuilderMode.SELECT) is not BuilderMode.SELECT:
            self.set_builder_mode(BuilderMode.SELECT, announce=False, force=True)
        if not announce:
            return
        label = workflow_state_label(state)
        current_message = ""
        try:
            current_message = str(self.statusBar().currentMessage())
        except Exception:
            current_message = ""
        if previous != state or label not in current_message:
            self.statusBar().showMessage(label, 3000)

    def _sync_workflow_state_for_molecule(self, mol: Optional[Molecule], *, announce: bool = True) -> WorkflowState:
        state = workflow_state_for_molecule(mol)
        self._set_current_workflow_state(state, announce=announce)
        return state

    def _builder_mode_tool_map(self) -> dict[str, BuilderMode]:
        return {
            "delete_atom": BuilderMode.DELETE,
            "add_hydrogen": BuilderMode.ADD_HYDROGEN,
            "remove_hydrogen": BuilderMode.REMOVE_HYDROGEN,
        }

    def _builder_mode_for_structure_builder_tool(self, tool: str | None) -> BuilderMode:
        if not tool:
            return BuilderMode.ADD_FRAGMENT
        return self._builder_mode_tool_map().get(str(tool), BuilderMode.ADD_FRAGMENT)

    def _sync_builder_mode_ui(self) -> None:
        mode = getattr(self, "current_builder_mode", BuilderMode.SELECT)
        try:
            self.setProperty("builder_mode", mode.value)
        except Exception:
            pass
        cursor = QtCore.Qt.CursorShape.ArrowCursor if mode is BuilderMode.SELECT else QtCore.Qt.CursorShape.CrossCursor
        try:
            self.setCursor(cursor)
        except Exception:
            pass
        for action_name, action_mode in (
            ("builder_delete_atom_action", BuilderMode.DELETE),
            ("builder_valence_up_action", BuilderMode.ADD_HYDROGEN),
            ("builder_valence_down_action", BuilderMode.REMOVE_HYDROGEN),
        ):
            action = getattr(self, action_name, None)
            if action is None:
                continue
            try:
                action.setProperty("builder_mode", action_mode.value)
                action.blockSignals(True)
                action.setChecked(mode is action_mode)
                action.blockSignals(False)
            except RuntimeError:
                continue

    def set_builder_mode(
        self,
        mode: str | BuilderMode,
        *,
        announce: bool = True,
        force: bool = False,
    ) -> bool:
        resolved = BuilderMode.normalize(mode)
        if not force and resolved is not BuilderMode.SELECT:
            state = getattr(self, "current_workflow_state", WorkflowState.EMPTY)
            caps = self._document_capabilities()
            if state is not WorkflowState.BUILDER or not bool(getattr(caps, "build_tools_enabled", False)):
                self.current_builder_mode = BuilderMode.SELECT
                self._sync_builder_mode_ui()
                if announce:
                    self.statusBar().showMessage(builder_mode_status_label(BuilderMode.SELECT), 3000)
                return False
        previous = getattr(self, "current_builder_mode", BuilderMode.SELECT)
        self.current_builder_mode = resolved
        self._sync_builder_mode_ui()
        if announce and (previous is not resolved or resolved is BuilderMode.SELECT):
            self.statusBar().showMessage(builder_mode_status_label(resolved), 3000)
        return True

    def _handle_builder_mode_escape(self, event) -> bool:  # noqa: ANN001
        try:
            is_escape = event.type() == QtCore.QEvent.Type.KeyPress and event.key() == QtCore.Qt.Key.Key_Escape
        except Exception:
            return False
        if not is_escape:
            return False
        if getattr(self, "current_builder_mode", BuilderMode.SELECT) is BuilderMode.SELECT:
            return False
        self.set_builder_mode(BuilderMode.SELECT)
        event.accept()
        return True

    def _sync_workflow_bottom_panel(self) -> None:
        """Deprecated no-op retained for source compatibility.

        The bottom workflow information panel was removed in alpha 1.1.113 to
        avoid building result/crystal/trajectory summaries during file loading
        and rapid tree navigation.  Workflow state is still tracked by
        ``current_workflow_state`` and the left tool area.
        """
        return
