from __future__ import annotations

"""Lazy controller for the single non-modal Molevia Help Center."""

from typing import Any

from molecule_editor.core.help_topics import context_help_topic


class HelpController:
    def __init__(self, parent: Any) -> None:
        self._parent = parent
        self._dialog = None

    @property
    def dialog(self):  # noqa: ANN201
        return self._dialog

    def _ensure_dialog(self):  # noqa: ANN201
        if self._dialog is None:
            from molecule_editor.gui.help_center import HelpCenterDialog
            self._dialog = HelpCenterDialog(self._parent)
        return self._dialog

    def show(self) -> None:
        self.show_topic("quick_start")

    def show_topic(self, topic_id: str, *, anchor: str | None = None) -> None:
        dialog = self._ensure_dialog()
        dialog.show_topic(topic_id, anchor=anchor)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def show_context_help(self) -> None:
        parent = self._parent
        state = getattr(parent, "current_workflow_state", None)
        mol = getattr(getattr(parent, "view", None), "molecule", None)
        source_format = str(getattr(mol, "source_format", "") or "") if mol is not None else ""
        metadata = getattr(mol, "metadata", {}) if mol is not None else {}
        if not isinstance(metadata, dict):
            metadata = {}
        program_id = str(metadata.get("program_id", "") or "")
        self.show_topic(context_help_topic(state, source_format=source_format, program_id=program_id))
