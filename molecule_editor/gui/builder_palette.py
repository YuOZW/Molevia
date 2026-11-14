from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from molecule_editor.core.fragment_library import FragmentLibrary
from molecule_editor.core.fragment_templates import FragmentTemplate


@dataclass(frozen=True)
class BuilderPaletteItem:
    """GUI-neutral description of a structure-builder palette entry."""

    item_id: str
    name: str
    source: str
    category: str = ""
    tooltip: str = ""


def palette_item_from_block(block: object) -> BuilderPaletteItem:
    return BuilderPaletteItem(
        item_id=str(getattr(block, "block_id", getattr(block, "template_id", ""))),
        name=str(getattr(block, "name", "")),
        source=str(getattr(block, "source", getattr(block, "category", ""))),
        category=str(getattr(block, "category", getattr(block, "source", ""))),
        tooltip=str(getattr(block, "name", "")),
    )


def palette_item_from_template(template: FragmentTemplate) -> BuilderPaletteItem:
    return BuilderPaletteItem(
        item_id=template.template_id,
        name=template.name,
        source="fragment_library",
        category=template.category,
        tooltip=f"{template.name} ({template.category})",
    )


def palette_items_from_library(library: FragmentLibrary | None = None) -> list[BuilderPaletteItem]:
    lib = library or FragmentLibrary()
    return [palette_item_from_template(t) for t in lib.all_templates().values()]


def group_palette_items(items: Iterable[BuilderPaletteItem]) -> dict[str, list[BuilderPaletteItem]]:
    grouped: dict[str, list[BuilderPaletteItem]] = {}
    for item in items:
        grouped.setdefault(item.category or item.source or "その他", []).append(item)
    return {key: sorted(value, key=lambda item: item.name.lower()) for key, value in sorted(grouped.items())}


def filter_palette_items(items: Sequence[BuilderPaletteItem], query: str) -> list[BuilderPaletteItem]:
    needle = str(query or "").strip().lower()
    if not needle:
        return list(items)
    return [
        item
        for item in items
        if needle in item.name.lower()
        or needle in item.item_id.lower()
        or needle in item.category.lower()
        or needle in item.source.lower()
    ]
