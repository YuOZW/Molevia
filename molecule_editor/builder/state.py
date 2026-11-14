from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Optional


BUILDER_SOURCE_TOOLS = frozenset({"periodic_table", "functional_groups"})
BUILDER_EDIT_TOOLS = frozenset({"delete_atom", "add_hydrogen", "remove_hydrogen"})
BUILDER_TOOLS = frozenset(BUILDER_SOURCE_TOOLS | BUILDER_EDIT_TOOLS)
_UNSET = object()


class BuilderMode(str, Enum):
    """High-level interaction mode for the structure builder."""

    BUILDING_BLOCK = "building_block"
    EDIT_TOOL = "edit_tool"
    IDLE = "idle"


@dataclass(frozen=True)
class SelectedBuildingBlock:
    """Persistent identity of the currently selected building block.

    The structure-builder GUI still owns the concrete ``BuildingBlock`` object.
    This value object stores only the stable identity needed for session restore,
    tests, and future command-based editing.
    """

    source: str
    block_id: str
    name: str = ""
    central_atom_index: int = 0
    leaving_hydrogen_index: Optional[int] = None

    @classmethod
    def from_block(cls, block: Any) -> "SelectedBuildingBlock":
        return cls(
            source=str(getattr(block, "source", "")),
            block_id=str(getattr(block, "block_id", "")),
            name=str(getattr(block, "name", "")),
            central_atom_index=int(getattr(block, "central_atom_index", 0) or 0),
            leaving_hydrogen_index=_optional_index(getattr(block, "leaving_hydrogen_index", None)),
        )

    def matches(self, block: Any) -> bool:
        return (
            str(getattr(block, "source", "")) == self.source
            and str(getattr(block, "block_id", "")) == self.block_id
        )


@dataclass(frozen=True)
class BuilderState:
    """UI-independent selection state for the structure builder.

    Version 1.1.44 introduced this as the first step toward command-based
    builder editing.  It intentionally does not depend on Qt, VTK, or the GUI
    ``BuildingBlock`` class so it can be tested independently.
    """

    selected_block: SelectedBuildingBlock
    selected_atom_index: int = 0
    active_tool: Optional[str] = None
    initialized: bool = False
    # New beta 1.2.32 fields are appended to preserve positional construction
    # used by older tests/extensions.
    leaving_hydrogen_index: Optional[int] = None
    pending_leaving_hydrogen_index: Optional[int] = None

    @classmethod
    def from_block(
        cls,
        block: Any,
        *,
        selected_atom_index: Optional[int] = None,
        leaving_hydrogen_index: Any = _UNSET,
        pending_leaving_hydrogen_index: Optional[int] = None,
        active_tool: Optional[str] = None,
        initialized: bool = False,
    ) -> "BuilderState":
        selection = SelectedBuildingBlock.from_block(block)
        atom_index = selection.central_atom_index if selected_atom_index is None else int(selected_atom_index)
        leaving_index = (
            selection.leaving_hydrogen_index
            if leaving_hydrogen_index is _UNSET
            else _optional_index(leaving_hydrogen_index)
        )
        return cls(
            selected_block=selection,
            selected_atom_index=max(0, atom_index),
            leaving_hydrogen_index=leaving_index,
            pending_leaving_hydrogen_index=_optional_index(pending_leaving_hydrogen_index),
            active_tool=sanitize_builder_tool(active_tool),
            initialized=bool(initialized),
        )

    @property
    def mode(self) -> BuilderMode:
        if self.active_tool in BUILDER_SOURCE_TOOLS:
            return BuilderMode.BUILDING_BLOCK
        if self.active_tool in BUILDER_EDIT_TOOLS:
            return BuilderMode.EDIT_TOOL
        return BuilderMode.IDLE

    def with_block(self, block: Any, *, active_tool: Optional[str] = None) -> "BuilderState":
        selection = SelectedBuildingBlock.from_block(block)
        tool = tool_for_block_source(selection.source) if active_tool is None else sanitize_builder_tool(active_tool)
        return replace(
            self,
            selected_block=selection,
            selected_atom_index=max(0, selection.central_atom_index),
            leaving_hydrogen_index=selection.leaving_hydrogen_index,
            pending_leaving_hydrogen_index=None,
            active_tool=tool,
            initialized=True,
        )

    def with_selected_atom(self, atom_index: int, *, atom_count: Optional[int] = None) -> "BuilderState":
        index = max(0, int(atom_index))
        if atom_count is not None and int(atom_count) > 0:
            index = min(index, int(atom_count) - 1)
        elif atom_count is not None:
            index = 0
        return replace(self, selected_atom_index=index, initialized=True)

    def with_leaving_hydrogen(self, atom_index: Optional[int], *, pending: bool = False) -> "BuilderState":
        index = _optional_index(atom_index)
        return replace(
            self,
            leaving_hydrogen_index=index,
            pending_leaving_hydrogen_index=index if pending else None,
            initialized=True,
        )

    def with_preview_atom_click(self, block: Any, atom_index: int) -> tuple["BuilderState", str]:
        """Select exactly one green atom and optionally form an adjacent H pair.

        Every valid atom is clickable, including hydrogen.  A click always
        makes that atom the sole green attachment selection.  A clicked non-H
        atom automatically selects one directly bonded terminal H in red when
        available.  When the previous click selected a hydrogen and the next
        clicked atom is directly bonded to it, that exact hydrogen becomes the
        red leaving atom.  A non-adjacent second click never leaves a misleading
        pair: the new atom selects only one of its own terminal hydrogens.
        """

        count = len(getattr(block, "atoms", ()) or ())
        index = int(atom_index)
        if index < 0 or index >= count:
            raise IndexError(index)

        pending = self.pending_leaving_hydrogen_index
        if pending is not None and pending != index and index in _block_neighbors(block, pending):
            return (
                replace(
                    self,
                    selected_atom_index=index,
                    leaving_hydrogen_index=pending,
                    pending_leaving_hydrogen_index=None,
                    initialized=True,
                ),
                "attachment_pair_selected",
            )

        is_hydrogen = _is_hydrogen(block, index)
        if is_hydrogen:
            return (
                replace(
                    self,
                    selected_atom_index=index,
                    leaving_hydrogen_index=None,
                    pending_leaving_hydrogen_index=index,
                    initialized=True,
                ),
                "hydrogen_selected",
            )

        leaving = _preferred_terminal_hydrogen(block, index)
        return (
            replace(
                self,
                selected_atom_index=index,
                leaving_hydrogen_index=leaving,
                pending_leaving_hydrogen_index=None,
                initialized=True,
            ),
            "attachment_atom_selected_with_leaving_hydrogen"
            if leaving is not None
            else "attachment_atom_selected",
        )

    def with_active_tool(self, tool: Optional[str]) -> "BuilderState":
        return replace(self, active_tool=sanitize_builder_tool(tool), initialized=True)


def _optional_index(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        index = int(value)
    except (TypeError, ValueError):
        return None
    return index if index >= 0 else None


def _block_neighbors(block: Any, atom_index: int) -> list[int]:
    index = int(atom_index)
    out: list[int] = []
    for bond in getattr(block, "bonds", ()) or ():
        i, j = int(getattr(bond, "i", -1)), int(getattr(bond, "j", -1))
        if i == index:
            out.append(j)
        elif j == index:
            out.append(i)
    return out


def _is_hydrogen(block: Any, atom_index: int) -> bool:
    atoms = getattr(block, "atoms", ()) or ()
    index = int(atom_index)
    if index < 0 or index >= len(atoms):
        return False
    return str(getattr(atoms[index], "symbol", "")).upper() == "H"


def _is_terminal_hydrogen(block: Any, atom_index: int) -> bool:
    atoms = getattr(block, "atoms", ()) or ()
    index = int(atom_index)
    if index < 0 or index >= len(atoms):
        return False
    symbol = str(getattr(atoms[index], "symbol", "")).upper()
    return symbol == "H" and len(_block_neighbors(block, index)) == 1


def _terminal_hydrogen_neighbors(block: Any, atom_index: int) -> list[int]:
    return [idx for idx in _block_neighbors(block, atom_index) if _is_terminal_hydrogen(block, idx)]


def _preferred_terminal_hydrogen(block: Any, atom_index: int) -> Optional[int]:
    """Return the deterministic red leaving H for a clicked non-H atom.

    A configured leaving H is preferred only when it is a terminal hydrogen
    directly attached to the clicked atom.  Otherwise the lowest-index
    terminal hydrogen on that atom is selected.  This keeps the red/green pair
    chemically contiguous while making every non-H click immediately useful.
    """

    candidates = sorted(_terminal_hydrogen_neighbors(block, atom_index))
    if not candidates:
        return None
    configured = _optional_index(getattr(block, "leaving_hydrogen_index", None))
    return configured if configured in candidates else candidates[0]


def sanitize_builder_tool(tool: Optional[str]) -> Optional[str]:
    if tool in BUILDER_TOOLS:
        return str(tool)
    return None


def tool_for_block_source(source: str) -> str:
    return "periodic_table" if source == "periodic_table" else "functional_groups"
