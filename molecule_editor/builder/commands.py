from __future__ import annotations

"""Command objects for undo-safe structure-builder geometry edits.

The first command layer deliberately keeps the existing snapshot-based undo
storage.  Each command owns *what* to change, while the caller owns *how* to
refresh the GUI after a successful commit.  This lets builder operations move
away from ad-hoc inline mutations without changing visible behaviour.
"""

import inspect
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, MutableMapping

from molecule_editor.core.edit_history import Snapshot, make_snapshot, restore_snapshot_data, snapshots_equal
from molecule_editor.core.models import Molecule
from molecule_editor.builder.rules import (
    apply_add_hydrogen_rule,
    apply_remove_hydrogen_rule,
    delete_atom_indices as delete_atom_indices_rule,
)


GeometryOperation = Callable[[Molecule], bool]


@dataclass(frozen=True)
class GeometryCommand:
    """A single undoable geometry edit.

    ``operation`` must mutate the supplied molecule and return ``True`` only
    when it actually intended to change geometry.  Snapshot comparison is still
    performed by :func:`execute_geometry_command`, so accidental no-ops are not
    committed to undo history.
    """

    title: str
    operation: GeometryOperation
    description: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def apply(self, mol: Molecule) -> bool:
        return bool(self.operation(mol))


@dataclass(frozen=True)
class GeometryCommandExecution:
    command: GeometryCommand
    changed: bool
    before: Snapshot
    after: Snapshot
    error: Exception | None = None

    @property
    def ok(self) -> bool:
        return self.changed and self.error is None


def execute_geometry_command(mol: Molecule, command: GeometryCommand) -> GeometryCommandExecution:
    """Execute ``command`` with snapshot rollback on errors and no-ops."""

    before = make_snapshot(mol)
    try:
        changed = command.apply(mol)
    except Exception as exc:  # pragma: no cover - exercised by callers/tests with synthetic command
        restore_snapshot_data(mol, before, mark_modified=False)
        return GeometryCommandExecution(command, False, before, make_snapshot(mol), error=exc)

    after = make_snapshot(mol)
    if not changed or snapshots_equal(after, before):
        restore_snapshot_data(mol, before, mark_modified=False)
        return GeometryCommandExecution(command, False, before, make_snapshot(mol))

    mol.modified = True
    return GeometryCommandExecution(command, True, before, after)


def delete_atoms_command(indices: Iterable[int], *, title: str = "構造ビルダー: 原子削除") -> GeometryCommand:
    indices_tuple = tuple(int(i) for i in indices)

    def operation(mol: Molecule) -> bool:
        return delete_atom_indices_rule(mol, indices_tuple) > 0

    return GeometryCommand(
        title=title,
        operation=operation,
        description="Delete selected atoms and incident bonds.",
        metadata={"kind": "builder_delete_atoms", "indices": indices_tuple},
    )


def add_hydrogen_command(
    indices: Iterable[int],
    add_hydrogen_to_atom: Callable[[Molecule, int], object],
    *,
    result: MutableMapping[str, int] | None = None,
    title: str = "構造ビルダー: 価数アップ",
) -> GeometryCommand:
    indices_tuple = tuple(int(i) for i in indices)

    def operation(mol: Molecule) -> bool:
        count = apply_add_hydrogen_rule(mol, indices_tuple, add_hydrogen_to_atom)
        if result is not None:
            result["count"] = count
        return count > 0

    return GeometryCommand(
        title=title,
        operation=operation,
        description="Add terminal hydrogens to selected atoms.",
        metadata={"kind": "builder_add_hydrogen", "indices": indices_tuple},
    )


def remove_hydrogen_command(
    indices: Iterable[int],
    remove_hydrogen_from_atom: Callable[[Molecule, int], bool],
    *,
    result: MutableMapping[str, int] | None = None,
    title: str = "構造ビルダー: 価数ダウン",
) -> GeometryCommand:
    indices_tuple = tuple(int(i) for i in indices)

    def operation(mol: Molecule) -> bool:
        count = apply_remove_hydrogen_rule(mol, indices_tuple, remove_hydrogen_from_atom)
        if result is not None:
            result["count"] = count
        return count > 0

    return GeometryCommand(
        title=title,
        operation=operation,
        description="Remove terminal hydrogens from selected atoms.",
        metadata={"kind": "builder_remove_hydrogen", "indices": indices_tuple},
    )


def attach_building_block_command(
    target_atom_index: int,
    block: Any,
    selected_block_atom: int,
    apply_building_block_to_atom: Callable[..., None],
    *,
    leaving_hydrogen_index: int | None = None,
    title: str = "構造ビルダー",
) -> GeometryCommand:
    target = int(target_atom_index)
    selected = int(selected_block_atom)
    leaving = int(leaving_hydrogen_index) if leaving_hydrogen_index is not None else None

    def operation(mol: Molecule) -> bool:
        positional = (mol, target, block, selected, leaving)
        legacy_positional = positional[:-1]
        try:
            signature = inspect.signature(apply_building_block_to_atom)
        except (TypeError, ValueError):
            # Built-in/extension callables may not expose a signature. Prefer
            # the current five-argument contract in that uncommon case.
            apply_building_block_to_atom(*positional)
        else:
            try:
                signature.bind(*positional)
            except TypeError:
                try:
                    signature.bind(*legacy_positional, leaving_hydrogen_index=leaving)
                except TypeError:
                    # Compatibility with beta 1.2.31 and older monkeypatches.
                    signature.bind(*legacy_positional)
                    apply_building_block_to_atom(*legacy_positional)
                else:
                    apply_building_block_to_atom(
                        *legacy_positional,
                        leaving_hydrogen_index=leaving,
                    )
            else:
                apply_building_block_to_atom(*positional)
        return True

    return GeometryCommand(
        title=title,
        operation=operation,
        description="Attach the selected building block to a target atom.",
        metadata={
            "kind": "builder_attach_block",
            "target_atom_index": target,
            "selected_block_atom": selected,
            "leaving_hydrogen_index": leaving,
            "block_id": str(getattr(block, "block_id", "")),
            "source": str(getattr(block, "source", "")),
        },
    )
