from __future__ import annotations

"""User fragment template manager facade."""

from pathlib import Path

from molecule_editor.core.fragment_library import FragmentLibrary, validate_fragment_library_payload
from molecule_editor.core.fragment_templates import FragmentTemplate
from molecule_editor.core.models import Molecule


class TemplateManagerModel:
    def __init__(self, library: FragmentLibrary | None = None) -> None:
        self.library = library or FragmentLibrary()
        self.last_warnings: tuple[str, ...] = ()

    def add_from_molecule(
        self,
        mol: Molecule,
        *,
        template_id: str,
        name: str = "",
        anchor_atom_index: int = 0,
        leaving_atom_indices: tuple[int, ...] = (),
    ) -> FragmentTemplate:
        return self.library.add_user_template_from_molecule(
            mol,
            template_id=template_id,
            name=name or template_id,
            anchor_atom_index=anchor_atom_index,
            leaving_atom_indices=leaving_atom_indices,
        )

    def save(self, path: str | Path) -> None:
        self.library.save_user_templates(path)

    def load(self, path: str | Path) -> None:
        self.library.load_user_templates(path)


__all__ = ["TemplateManagerModel", "FragmentLibrary", "validate_fragment_library_payload"]
