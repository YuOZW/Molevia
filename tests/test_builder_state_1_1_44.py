from __future__ import annotations

from dataclasses import dataclass

from molecule_editor.builder.state import BuilderMode, BuilderState, SelectedBuildingBlock, sanitize_builder_tool, tool_for_block_source


@dataclass(frozen=True)
class FakeBlock:
    source: str
    block_id: str
    name: str
    central_atom_index: int


def test_selected_building_block_captures_stable_identity_without_gui() -> None:
    block = FakeBlock("periodic_table", "C_tetrahedral", "C tetrahedral", 2)

    selection = SelectedBuildingBlock.from_block(block)

    assert selection.source == "periodic_table"
    assert selection.block_id == "C_tetrahedral"
    assert selection.name == "C tetrahedral"
    assert selection.central_atom_index == 2
    assert selection.matches(block)
    assert not selection.matches(FakeBlock("functional_groups", "C_tetrahedral", "C tetrahedral", 2))


def test_builder_state_tracks_block_atom_and_tool_as_value_object() -> None:
    block = FakeBlock("functional_groups", "methyl", "Methyl", 1)

    state = BuilderState.from_block(block)
    assert state.selected_block.block_id == "methyl"
    assert state.selected_atom_index == 1
    assert state.active_tool is None
    assert state.mode is BuilderMode.IDLE

    state = state.with_active_tool("functional_groups")
    assert state.active_tool == "functional_groups"
    assert state.mode is BuilderMode.BUILDING_BLOCK

    state = state.with_selected_atom(99, atom_count=3)
    assert state.selected_atom_index == 2

    state = state.with_active_tool("delete_atom")
    assert state.mode is BuilderMode.EDIT_TOOL


def test_builder_state_switches_block_and_uses_source_tool() -> None:
    initial = FakeBlock("functional_groups", "methyl", "Methyl", 0)
    periodic = FakeBlock("periodic_table", "O_bent", "O bent", 3)
    state = BuilderState.from_block(initial, active_tool="delete_atom", initialized=True)

    changed = state.with_block(periodic)

    assert changed.selected_block.block_id == "O_bent"
    assert changed.selected_atom_index == 3
    assert changed.active_tool == "periodic_table"
    assert changed.initialized is True


def test_builder_tool_helpers_sanitize_unknown_values() -> None:
    assert sanitize_builder_tool("add_hydrogen") == "add_hydrogen"
    assert sanitize_builder_tool("unknown") is None
    assert sanitize_builder_tool(None) is None
    assert tool_for_block_source("periodic_table") == "periodic_table"
    assert tool_for_block_source("functional_groups") == "functional_groups"
    assert tool_for_block_source("anything_else") == "functional_groups"
