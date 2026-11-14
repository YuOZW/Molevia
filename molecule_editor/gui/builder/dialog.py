from __future__ import annotations

"""Model-first entry point for the next-generation structure builder dialog.

The production UI still uses ``StructureBuilderDialog``.  This module provides a
small facade that future Qt widgets can bind to without moving editing logic
back into a monolithic dialog.
"""

from molecule_editor.core.builder_ui_models import BuilderDialogModel, BuilderFeedback
from molecule_editor.core.fragment_attach import FragmentAttachOptions
from molecule_editor.core.models import Molecule


class BuilderDialogFacade:
    def __init__(self, model: BuilderDialogModel | None = None) -> None:
        self.model = model or BuilderDialogModel.create()

    def select_template(self, template_id: str) -> str:
        template = self.model.select_template(template_id)
        return template.name

    def preview_on_atom(
        self,
        mol: Molecule,
        atom_index: int,
        *,
        reverse_orientation: bool = False,
        clean_after_attach: bool = False,
    ) -> BuilderFeedback:
        template = self.model.library.get(self.model.selected_template_id)
        options = FragmentAttachOptions(
            reverse_orientation=reverse_orientation,
            clean_after_attach=clean_after_attach,
            mark_modified=False,
        )
        self.model.preview.update_fragment_preview(mol, atom_index, template, options)
        return self.model.preview.feedback


__all__ = ["BuilderDialogFacade", "BuilderDialogModel", "BuilderFeedback"]
