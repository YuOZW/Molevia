from __future__ import annotations

"""GUI-neutral models for the next-generation structure builder UI.

These classes keep the planned GaussView-like builder dialog testable without
requiring PySide6/VTK.  Qt widgets can bind to these models, while the legacy
``StructureBuilderDialog`` remains available as a compatibility wrapper.
"""

from dataclasses import dataclass, field
from typing import Iterable

from molecule_editor.core.builder_modes import BuilderMode
from molecule_editor.core.fragment_library import FragmentLibrary, fragment_template_tags, fragment_preferred_geometry
from molecule_editor.core.fragment_attach import FragmentAttachOptions
from molecule_editor.core.fragment_preview import FragmentAttachmentPreview, preview_fragment_attachment
from molecule_editor.core.fragment_templates import FragmentTemplate
from molecule_editor.core.models import Molecule


@dataclass(frozen=True)
class BuilderPaletteEntry:
    template_id: str
    name: str
    category: str
    tags: tuple[str, ...] = ()
    preferred_geometry: str = ""
    atom_count: int = 0
    anchor_atom_index: int = 0
    leaving_atom_count: int = 0

    @property
    def search_text(self) -> str:
        return " ".join((self.template_id, self.name, self.category, self.preferred_geometry, *self.tags)).lower()

    @classmethod
    def from_template(cls, template: FragmentTemplate) -> "BuilderPaletteEntry":
        return cls(
            template_id=template.template_id,
            name=template.name,
            category=template.category or "common",
            tags=fragment_template_tags(template),
            preferred_geometry=fragment_preferred_geometry(template),
            atom_count=len(template.atoms),
            anchor_atom_index=int(template.anchor_atom_index),
            leaving_atom_count=len(template.leaving_atom_indices),
        )


@dataclass
class BuilderPaletteModel:
    entries: list[BuilderPaletteEntry] = field(default_factory=list)

    @classmethod
    def from_library(cls, library: FragmentLibrary | None = None) -> "BuilderPaletteModel":
        lib = library or FragmentLibrary()
        entries = [BuilderPaletteEntry.from_template(t) for t in lib.all_templates().values()]
        return cls(sorted(entries, key=lambda e: (e.category.lower(), e.name.lower(), e.template_id.lower())))

    def categories(self) -> tuple[str, ...]:
        return tuple(sorted({entry.category for entry in self.entries}))

    def filter(self, query: str = "", category: str = "") -> list[BuilderPaletteEntry]:
        q = str(query or "").strip().lower()
        cat = str(category or "").strip().lower()
        out: list[BuilderPaletteEntry] = []
        for entry in self.entries:
            if cat and entry.category.lower() != cat:
                continue
            if q and q not in entry.search_text:
                continue
            out.append(entry)
        return out

    def grouped(self) -> dict[str, list[BuilderPaletteEntry]]:
        groups: dict[str, list[BuilderPaletteEntry]] = {}
        for entry in self.entries:
            groups.setdefault(entry.category, []).append(entry)
        return {key: groups[key] for key in sorted(groups)}


@dataclass
class BuilderModeToolbarModel:
    active_mode: BuilderMode = BuilderMode.SELECT
    enabled_modes: tuple[BuilderMode, ...] = (
        BuilderMode.SELECT,
        BuilderMode.ADD_FRAGMENT,
        BuilderMode.REPLACE_ATOM,
        BuilderMode.CHANGE_ELEMENT,
        BuilderMode.CREATE_BOND,
        BuilderMode.DELETE_ATOM,
        BuilderMode.ADD_HYDROGEN,
        BuilderMode.REMOVE_HYDROGEN,
    )

    def set_active(self, mode: str | BuilderMode) -> BuilderMode:
        normalized = BuilderMode.normalize(mode)
        if normalized not in self.enabled_modes:
            raise ValueError(f"Builder mode is disabled: {normalized.value}")
        self.active_mode = normalized
        return self.active_mode


@dataclass(frozen=True)
class BuilderFeedback:
    ok: bool
    message: str
    warnings: tuple[str, ...] = ()


@dataclass
class BuilderPreviewPanelModel:
    preview: FragmentAttachmentPreview | None = None
    feedback: BuilderFeedback = BuilderFeedback(True, "プレビュー対象を選択してください。")

    def update_fragment_preview(
        self,
        mol: Molecule,
        atom_index: int,
        template: FragmentTemplate,
        options: FragmentAttachOptions | None = None,
    ) -> FragmentAttachmentPreview:
        preview = preview_fragment_attachment(mol, atom_index, template, options)
        warnings: list[str] = []
        if preview.has_collisions:
            warnings.append("近接原子との衝突候補があります。")
        if preview.removed_target_h_count == 0:
            warnings.append("削除対象Hが見つかりません。付加後の価数を確認してください。")
        warnings.extend(preview.valence_warnings)
        self.preview = preview
        self.feedback = BuilderFeedback(not warnings, preview.message, tuple(warnings))
        return preview

    def clear(self) -> None:
        self.preview = None
        self.feedback = BuilderFeedback(True, "プレビュー対象を選択してください。")


@dataclass
class BuilderDialogModel:
    library: FragmentLibrary = field(default_factory=FragmentLibrary)
    palette: BuilderPaletteModel = field(default_factory=BuilderPaletteModel)
    modes: BuilderModeToolbarModel = field(default_factory=BuilderModeToolbarModel)
    preview: BuilderPreviewPanelModel = field(default_factory=BuilderPreviewPanelModel)
    selected_template_id: str = ""

    @classmethod
    def create(cls, library: FragmentLibrary | None = None) -> "BuilderDialogModel":
        lib = library or FragmentLibrary()
        palette = BuilderPaletteModel.from_library(lib)
        first = palette.entries[0].template_id if palette.entries else ""
        return cls(library=lib, palette=palette, selected_template_id=first)

    def select_template(self, template_id: str) -> FragmentTemplate:
        template = self.library.get(template_id)
        self.selected_template_id = template.template_id
        return template

    def refresh_palette(self) -> None:
        self.palette = BuilderPaletteModel.from_library(self.library)

