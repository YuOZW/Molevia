"""Domain-level helpers for the structure builder.

The GUI package remains under :mod:`molecule_editor.gui.builder`; this package
holds UI-independent builder state and command logic introduced during the
refactoring roadmap.
"""


from .commands import (
    GeometryCommand,
    GeometryCommandExecution,
    add_hydrogen_command,
    attach_building_block_command,
    delete_atoms_command,
    execute_geometry_command,
    remove_hydrogen_command,
)

from .state import (
    BUILDER_EDIT_TOOLS,
    BUILDER_SOURCE_TOOLS,
    BUILDER_TOOLS,
    BuilderMode,
    BuilderState,
    SelectedBuildingBlock,
    sanitize_builder_tool,
    tool_for_block_source,
)

__all__ = [
    "remove_hydrogen_command",
    "execute_geometry_command",
    "delete_atoms_command",
    "attach_building_block_command",
    "add_hydrogen_command",
    "GeometryCommandExecution",
    "GeometryCommand",
    "BUILDER_EDIT_TOOLS",
    "BUILDER_SOURCE_TOOLS",
    "BUILDER_TOOLS",
    "BuilderMode",
    "BuilderState",
    "SelectedBuildingBlock",
    "sanitize_builder_tool",
    "tool_for_block_source",
]
