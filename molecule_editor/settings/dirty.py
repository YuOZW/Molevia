from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from molecule_editor.core.models import Molecule
from molecule_editor.settings.registry import SettingsRegistry, DEFAULT_SETTINGS_REGISTRY
from molecule_editor.settings.structure_profile import StructureSettingsProfile


@dataclass
class DirtyState:
    categories: set[str] = field(default_factory=set)

    def mark(self, categories: Iterable[str]) -> None:
        self.categories.update(str(item) for item in categories)

    def clear(self, categories: Iterable[str] | None = None) -> None:
        if categories is None:
            self.categories.clear()
            return
        for category in categories:
            self.categories.discard(str(category))

    def is_dirty(self, category: str) -> bool:
        return str(category) in self.categories


def invalidation_categories_for_settings(keys: Iterable[str], registry: SettingsRegistry | None = None) -> set[str]:
    registry = registry or DEFAULT_SETTINGS_REGISTRY
    categories: set[str] = set()
    for key in keys:
        categories.update(registry.get(key).invalidates)
    return categories


def mark_molecule_dirty(molecule: Molecule, categories: Iterable[str]) -> set[str]:
    profile = StructureSettingsProfile(molecule)
    current = profile.dirty_categories()
    current.update(str(item) for item in categories)
    profile.set_dirty_categories(current)
    return current


def clear_molecule_dirty(molecule: Molecule, categories: Iterable[str] | None = None) -> set[str]:
    profile = StructureSettingsProfile(molecule)
    current = profile.dirty_categories()
    if categories is None:
        current.clear()
    else:
        for category in categories:
            current.discard(str(category))
    profile.set_dirty_categories(current)
    return current
