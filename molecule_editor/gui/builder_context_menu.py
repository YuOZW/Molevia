from __future__ import annotations

"""GUI-neutral context-menu action descriptions for the builder."""

from dataclasses import dataclass

from molecule_editor.core.builder_modes import BuilderMode, BuilderOperationIntent
from molecule_editor.core.fragment_library import FragmentLibrary


@dataclass(frozen=True)
class BuilderContextAction:
    action_id: str
    text: str
    intent: BuilderOperationIntent | None = None
    enabled: bool = True
    tooltip: str = ""
    group: str = "edit"

    @property
    def is_builder_intent(self) -> bool:
        return self.intent is not None


def atom_context_actions(atom_index: int, *, library: FragmentLibrary | None = None, read_only: bool = False) -> list[BuilderContextAction]:
    lib = library or FragmentLibrary()
    editable = not bool(read_only)
    actions = [
        BuilderContextAction("atom_properties", "原子プロパティ...", None, enabled=editable, group="properties"),
        BuilderContextAction("change_element", "元素を変更...", BuilderOperationIntent(BuilderMode.CHANGE_ELEMENT, (int(atom_index),), element="C"), enabled=editable),
        BuilderContextAction("delete_atom", "原子を削除", BuilderOperationIntent(BuilderMode.DELETE_ATOM, (int(atom_index),)), enabled=editable),
        BuilderContextAction("add_hydrogen", "水素を追加", BuilderOperationIntent(BuilderMode.ADD_HYDROGEN, (int(atom_index),)), enabled=editable),
        BuilderContextAction("remove_hydrogen", "水素を削除", BuilderOperationIntent(BuilderMode.REMOVE_HYDROGEN, (int(atom_index),)), enabled=editable),
        BuilderContextAction("make_constraint", "選択から制約/Scan...", None, enabled=True, group="calculation"),
    ]
    for template in lib.search()[:12]:
        actions.append(
            BuilderContextAction(
                f"attach:{template.template_id}",
                f"{template.name}を付加",
                BuilderOperationIntent(BuilderMode.ADD_FRAGMENT, (int(atom_index),), template_id=template.template_id),
                enabled=editable,
                tooltip=template.category,
                group="fragment",
            )
        )
    return actions


def bond_context_actions(i: int, j: int, *, bond_index: int | None = None, read_only: bool = False) -> list[BuilderContextAction]:
    editable = not bool(read_only)
    return [
        BuilderContextAction("bond_properties", "結合プロパティ...", None, enabled=editable, group="properties"),
        BuilderContextAction("single_bond", "単結合にする", BuilderOperationIntent(BuilderMode.CREATE_BOND, (int(i), int(j)), bond_order=1), enabled=editable),
        BuilderContextAction("double_bond", "二重結合にする", BuilderOperationIntent(BuilderMode.CREATE_BOND, (int(i), int(j)), bond_order=2), enabled=editable),
        BuilderContextAction("triple_bond", "三重結合にする", BuilderOperationIntent(BuilderMode.CREATE_BOND, (int(i), int(j)), bond_order=3), enabled=editable),
        BuilderContextAction("aromatic_bond", "芳香族結合にする", BuilderOperationIntent(BuilderMode.CREATE_BOND, (int(i), int(j)), bond_order=4), enabled=editable),
        BuilderContextAction("make_constraint", "選択から制約/Scan...", None, enabled=True, group="calculation"),
    ]
