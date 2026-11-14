from __future__ import annotations

"""Shortcut registry and conflict validation for Molevia."""

from dataclasses import asdict, dataclass
from typing import Mapping


@dataclass(frozen=True)
class ShortcutDefinition:
    action_id: str
    label: str
    default_sequence: str
    context: str = "main_window"
    editable: bool = True

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def default_shortcuts() -> dict[str, ShortcutDefinition]:
    return {
        "file.open": ShortcutDefinition("file.open", "Open files", "Ctrl+O"),
        "file.save": ShortcutDefinition("file.save", "Save current structure", "Ctrl+S"),
        "file.save_as": ShortcutDefinition("file.save_as", "Save as", "Ctrl+Shift+S"),
        "edit.undo": ShortcutDefinition("edit.undo", "Undo", "Ctrl+Z"),
        "edit.redo": ShortcutDefinition("edit.redo", "Redo", "Ctrl+Y"),
        "edit.select_all": ShortcutDefinition("edit.select_all", "Select all atoms", ""),
        "edit.delete": ShortcutDefinition("edit.delete", "Delete selected atoms", "Del"),
        "edit.change_bond": ShortcutDefinition("edit.change_bond", "Change bond", "Ctrl+B"),
        "edit.change_angle": ShortcutDefinition("edit.change_angle", "Change bond angle", "Ctrl+A"),
        "edit.change_dihedral": ShortcutDefinition("edit.change_dihedral", "Change dihedral angle", "Ctrl+D"),
        "view.center": ShortcutDefinition("view.center", "Center view", "F"),
        "tools.builder": ShortcutDefinition("tools.builder", "Open structure builder", ""),
        "tools.calculation_setup": ShortcutDefinition("tools.calculation_setup", "Open calculation setup", "Ctrl+R"),
        "help.manual": ShortcutDefinition("help.manual", "Open workflow help", "F1"),
    }


def effective_shortcuts(overrides: Mapping[str, str] | None = None) -> dict[str, str]:
    overrides = overrides or {}
    shortcuts = {key: value.default_sequence for key, value in default_shortcuts().items()}
    for action_id, sequence in overrides.items():
        if action_id in shortcuts:
            shortcuts[action_id] = str(sequence).strip()
    return shortcuts


def find_shortcut_conflicts(overrides: Mapping[str, str] | None = None) -> dict[str, list[str]]:
    conflicts: dict[str, list[str]] = {}
    for action_id, sequence in effective_shortcuts(overrides).items():
        normalized = normalize_shortcut(sequence)
        if not normalized:
            continue
        conflicts.setdefault(normalized, []).append(action_id)
    return {sequence: actions for sequence, actions in conflicts.items() if len(actions) > 1}


def normalize_shortcut(sequence: str) -> str:
    return "+".join(part.strip().title() for part in str(sequence).replace(" ", "").split("+") if part.strip())
