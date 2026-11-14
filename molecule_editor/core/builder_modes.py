from __future__ import annotations

"""GUI-neutral builder operation modes.

The 1.1.71 builder-mode system separates explicit UI modes from older
controller operation names.  Compatibility aliases are kept so pre-existing
controllers and tests can continue to use names such as ``CREATE_BOND`` and
``DELETE_ATOM`` while new UI code can reason about GaussView-like modes such
as ``SELECT`` and ``ADD_BOND``.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Sequence


class BuilderMode(str, Enum):
    # 1.1.71 explicit UI modes
    SELECT = "select"
    ADD_ATOM = "add_atom"
    REPLACE_ATOM = "replace_atom"
    ADD_BOND = "add_bond"
    CHANGE_BOND_ORDER = "change_bond_order"
    ADD_FRAGMENT = "add_fragment"
    EDIT_GEOMETRY = "edit_geometry"
    DELETE = "delete"

    # Compatibility names used by the earlier controller/palette foundation.
    CHANGE_ELEMENT = "add_atom"
    CREATE_BOND = "add_bond"
    DELETE_ATOM = "delete"
    ADD_HYDROGEN = "add_hydrogen"
    REMOVE_HYDROGEN = "remove_hydrogen"

    @classmethod
    def normalize(cls, value: str | "BuilderMode") -> "BuilderMode":
        if isinstance(value, cls):
            return value
        text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
        aliases = {
            "idle": cls.SELECT,
            "select": cls.SELECT,
            "selection": cls.SELECT,
            "pick": cls.SELECT,
            "atom": cls.ADD_ATOM,
            "add_atom": cls.ADD_ATOM,
            "element": cls.ADD_ATOM,
            "change_element": cls.ADD_ATOM,
            "attach": cls.ADD_FRAGMENT,
            "fragment": cls.ADD_FRAGMENT,
            "add": cls.ADD_FRAGMENT,
            "building_block": cls.ADD_FRAGMENT,
            "substitute": cls.REPLACE_ATOM,
            "replace": cls.REPLACE_ATOM,
            "replace_atom": cls.REPLACE_ATOM,
            "bond": cls.ADD_BOND,
            "create_bond": cls.ADD_BOND,
            "add_bond": cls.ADD_BOND,
            "change_bond": cls.CHANGE_BOND_ORDER,
            "change_bond_order": cls.CHANGE_BOND_ORDER,
            "bond_order": cls.CHANGE_BOND_ORDER,
            "geometry": cls.EDIT_GEOMETRY,
            "edit_geometry": cls.EDIT_GEOMETRY,
            "distance": cls.EDIT_GEOMETRY,
            "angle": cls.EDIT_GEOMETRY,
            "dihedral": cls.EDIT_GEOMETRY,
            "delete": cls.DELETE,
            "delete_atom": cls.DELETE,
            "remove_atom": cls.DELETE,
            "add_h": cls.ADD_HYDROGEN,
            "add_hydrogen": cls.ADD_HYDROGEN,
            "valence_up": cls.ADD_HYDROGEN,
            "remove_h": cls.REMOVE_HYDROGEN,
            "remove_hydrogen": cls.REMOVE_HYDROGEN,
            "valence_down": cls.REMOVE_HYDROGEN,
        }
        if text in aliases:
            return aliases[text]
        return cls(text)


def builder_mode_status_label(mode: str | BuilderMode) -> str:
    resolved = BuilderMode.normalize(mode)
    return f"Builder mode: {resolved.name}"


@dataclass(frozen=True)
class BuilderOperationIntent:
    mode: BuilderMode
    selected_atom_indices: tuple[int, ...] = ()
    template_id: str = ""
    element: str = ""
    bond_order: int = 1

    def required_selection_count(self) -> int:
        if self.mode in {BuilderMode.ADD_BOND, BuilderMode.CHANGE_BOND_ORDER}:
            return 2
        if self.mode in {
            BuilderMode.ADD_ATOM,
            BuilderMode.ADD_FRAGMENT,
            BuilderMode.REPLACE_ATOM,
            BuilderMode.DELETE,
            BuilderMode.EDIT_GEOMETRY,
            BuilderMode.ADD_HYDROGEN,
            BuilderMode.REMOVE_HYDROGEN,
        }:
            return 1
        return 0

    def validate(self) -> None:
        if len(self.selected_atom_indices) < self.required_selection_count():
            raise ValueError(f"{self.mode.value} requires at least {self.required_selection_count()} selected atom(s)")
        if self.mode in {BuilderMode.ADD_FRAGMENT, BuilderMode.REPLACE_ATOM} and not self.template_id:
            raise ValueError(f"{self.mode.value} requires a template_id")
        if self.mode == BuilderMode.ADD_ATOM and not self.element:
            raise ValueError("add_atom requires an element symbol")
        if self.mode in {BuilderMode.ADD_BOND, BuilderMode.CHANGE_BOND_ORDER} and self.bond_order < 1:
            raise ValueError(f"{self.mode.value} requires a positive bond_order")


def intent_from_selection(
    mode: str | BuilderMode,
    selection: Sequence[int],
    *,
    template_id: str = "",
    element: str = "",
    bond_order: int = 1,
) -> BuilderOperationIntent:
    intent = BuilderOperationIntent(
        mode=BuilderMode.normalize(mode),
        selected_atom_indices=tuple(int(i) for i in selection),
        template_id=str(template_id or ""),
        element=str(element or ""),
        bond_order=int(bond_order),
    )
    intent.validate()
    return intent
