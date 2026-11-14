from __future__ import annotations

"""Gaussian ModRedundant constraint/scan helpers.

This module is intentionally Qt-free.  It turns selected atom indices into
validated Gaussian ModRedundant lines so the calculation setup GUI can offer a
GaussView-like constraint editor without embedding chemistry formatting logic in
widgets.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Sequence

from molecule_editor.core.measurements import angle_deg, dihedral_deg, distance
from molecule_editor.core.models import Molecule
from molecule_editor.core.structure_editing import valid_atom_indices


class InternalCoordinateKind(str, Enum):
    ATOM = "X"
    BOND = "B"
    ANGLE = "A"
    DIHEDRAL = "D"

    @property
    def arity(self) -> int:
        return {
            InternalCoordinateKind.ATOM: 1,
            InternalCoordinateKind.BOND: 2,
            InternalCoordinateKind.ANGLE: 3,
            InternalCoordinateKind.DIHEDRAL: 4,
        }[self]

    @property
    def label(self) -> str:
        return {self.ATOM: "Atom", self.BOND: "Bond", self.ANGLE: "Angle", self.DIHEDRAL: "Dihedral"}[self]

    @classmethod
    def from_atom_count(cls, count: int) -> "InternalCoordinateKind":
        if int(count) == 1:
            return cls.ATOM
        if int(count) == 2:
            return cls.BOND
        if int(count) == 3:
            return cls.ANGLE
        if int(count) == 4:
            return cls.DIHEDRAL
        raise ValueError("ModRedundant entries require 1, 2, 3, or 4 atoms")

    @classmethod
    def normalize(cls, value: str | "InternalCoordinateKind") -> "InternalCoordinateKind":
        if isinstance(value, cls):
            return value
        text = str(value or "").strip().upper()
        aliases = {
            "X": cls.ATOM,
            "ATOM": cls.ATOM,
            "CARTESIAN": cls.ATOM,
            "B": cls.BOND,
            "BOND": cls.BOND,
            "R": cls.BOND,
            "A": cls.ANGLE,
            "ANGLE": cls.ANGLE,
            "D": cls.DIHEDRAL,
            "DIHEDRAL": cls.DIHEDRAL,
            "TORSION": cls.DIHEDRAL,
        }
        if text not in aliases:
            raise ValueError(f"Unsupported ModRedundant coordinate kind: {value!r}")
        return aliases[text]


class ModRedundantAction(str, Enum):
    FREEZE = "F"
    SCAN = "S"
    KILL = "K"
    BUILD = "B"

    @classmethod
    def normalize(cls, value: str | "ModRedundantAction") -> "ModRedundantAction":
        if isinstance(value, cls):
            return value
        text = str(value or "").strip().upper()
        aliases = {
            "F": cls.FREEZE,
            "FREEZE": cls.FREEZE,
            "FIX": cls.FREEZE,
            "S": cls.SCAN,
            "SCAN": cls.SCAN,
            "K": cls.KILL,
            "KILL": cls.KILL,
            "REMOVE": cls.KILL,
            "B": cls.BUILD,
            "BUILD": cls.BUILD,
        }
        if text not in aliases:
            raise ValueError(f"Unsupported ModRedundant action: {value!r}")
        return aliases[text]


@dataclass(frozen=True)
class ModRedundantEntry:
    kind: InternalCoordinateKind
    atom_indices: tuple[int, ...]
    action: ModRedundantAction = ModRedundantAction.FREEZE
    steps: int | None = None
    step_size: float | None = None
    comment: str = ""

    def __post_init__(self) -> None:
        kind = InternalCoordinateKind.normalize(self.kind)
        action = ModRedundantAction.normalize(self.action)
        indices = tuple(int(i) for i in self.atom_indices)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "action", action)
        object.__setattr__(self, "atom_indices", indices)
        if len(indices) != kind.arity:
            raise ValueError(f"{kind.label} requires {kind.arity} atoms")
        if len(set(indices)) != len(indices):
            raise ValueError("ModRedundant atom indices must be unique")
        if any(i < 0 for i in indices):
            raise ValueError("ModRedundant atom indices are zero-based and must be non-negative")
        if action == ModRedundantAction.SCAN:
            if self.steps is None or self.step_size is None:
                raise ValueError("Scan entries require steps and step_size")
            if int(self.steps) <= 0:
                raise ValueError("Scan steps must be positive")
        elif self.steps is not None or self.step_size is not None:
            raise ValueError("Only scan entries may define steps or step_size")

    @classmethod
    def freeze(cls, atom_indices: Sequence[int]) -> "ModRedundantEntry":
        kind = InternalCoordinateKind.from_atom_count(len(atom_indices))
        return cls(kind=kind, atom_indices=tuple(int(i) for i in atom_indices), action=ModRedundantAction.FREEZE)

    @classmethod
    def scan(cls, atom_indices: Sequence[int], *, steps: int, step_size: float) -> "ModRedundantEntry":
        kind = InternalCoordinateKind.from_atom_count(len(atom_indices))
        return cls(kind=kind, atom_indices=tuple(int(i) for i in atom_indices), action=ModRedundantAction.SCAN, steps=int(steps), step_size=float(step_size))

    def to_gaussian_line(self) -> str:
        parts = [self.kind.value, *(str(i + 1) for i in self.atom_indices), self.action.value]
        if self.action == ModRedundantAction.SCAN:
            parts.extend([str(int(self.steps or 0)), f"{float(self.step_size or 0.0):g}"])
        line = " ".join(parts)
        if self.comment.strip():
            line += f"  ! {self.comment.strip()}"
        return line

    @classmethod
    def parse(cls, line: str) -> "ModRedundantEntry | None":
        text = str(line or "").split("!", 1)[0].strip()
        if not text:
            return None
        tokens = text.split()
        if len(tokens) < 3:
            return None
        try:
            kind = InternalCoordinateKind.normalize(tokens[0])
        except ValueError:
            return None
        arity = kind.arity
        if len(tokens) < 1 + arity + 1:
            return None
        try:
            atoms = tuple(int(tok) - 1 for tok in tokens[1 : 1 + arity])
            action = ModRedundantAction.normalize(tokens[1 + arity])
        except ValueError:
            return None
        if action == ModRedundantAction.SCAN:
            if len(tokens) < 1 + arity + 3:
                return None
            try:
                return cls(kind, atoms, action, steps=int(tokens[2 + arity]), step_size=float(tokens[3 + arity]))
            except ValueError:
                return None
        try:
            return cls(kind, atoms, action)
        except ValueError:
            return None


def entries_from_text(text: str) -> list[ModRedundantEntry]:
    entries: list[ModRedundantEntry] = []
    for line in str(text or "").splitlines():
        entry = ModRedundantEntry.parse(line)
        if entry is not None:
            entries.append(entry)
    return entries


def lines_from_entries(entries: Iterable[ModRedundantEntry]) -> tuple[str, ...]:
    return tuple(entry.to_gaussian_line() for entry in entries)


def entry_from_selection(
    atom_indices: Sequence[int],
    *,
    action: str | ModRedundantAction = ModRedundantAction.FREEZE,
    steps: int | None = None,
    step_size: float | None = None,
) -> ModRedundantEntry:
    indices = tuple(int(i) for i in atom_indices)
    normalized = ModRedundantAction.normalize(action)
    if normalized == ModRedundantAction.SCAN:
        return ModRedundantEntry.scan(indices, steps=int(steps or 0), step_size=float(step_size or 0.0))
    kind = InternalCoordinateKind.from_atom_count(len(indices))
    return ModRedundantEntry(kind, indices, normalized)


def entry_from_molecule_selection(
    mol: Molecule,
    atom_indices: Sequence[int],
    *,
    action: str | ModRedundantAction = ModRedundantAction.FREEZE,
    steps: int | None = None,
    step_size: float | None = None,
) -> ModRedundantEntry:
    valid = tuple(valid_atom_indices(mol, atom_indices))
    return entry_from_selection(valid, action=action, steps=steps, step_size=step_size)


def measured_value(mol: Molecule, entry: ModRedundantEntry) -> float | None:
    indices = entry.atom_indices
    if any(i < 0 or i >= len(mol.atoms) for i in indices):
        return None
    atoms = [mol.atoms[i] for i in indices]
    if entry.kind == InternalCoordinateKind.BOND:
        return distance(atoms[0], atoms[1])
    if entry.kind == InternalCoordinateKind.ANGLE:
        return angle_deg(atoms[0], atoms[1], atoms[2])
    if entry.kind == InternalCoordinateKind.DIHEDRAL:
        return dihedral_deg(atoms[0], atoms[1], atoms[2], atoms[3])
    return None


def human_summary(entry: ModRedundantEntry, mol: Molecule | None = None) -> str:
    atoms = "-".join(str(i + 1) for i in entry.atom_indices)
    action = "scan" if entry.action == ModRedundantAction.SCAN else "freeze" if entry.action == ModRedundantAction.FREEZE else entry.action.value
    value = measured_value(mol, entry) if mol is not None else None
    suffix = ""
    if value is not None:
        unit = "Å" if entry.kind == InternalCoordinateKind.BOND else "°"
        suffix = f" ({value:.4f} {unit})"
    if entry.action == ModRedundantAction.SCAN:
        suffix += f"; {entry.steps} steps x {entry.step_size:g}"
    return f"{entry.kind.label} {atoms}: {action}{suffix}"
