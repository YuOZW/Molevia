"""GUI-neutral operations for ordered multi-structure documents."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4

from molecule_editor.core.documents import clone_as_editable_molecule
from molecule_editor.core.models import Molecule
from molecule_editor.core.molecule_io import molecule_to_xyz_text


@dataclass
class StructureSet:
    """An ordered set of structures represented by one tree root.

    The application still owns the individual ``Molecule`` instances.  This
    model records only their grouping and whether membership can be edited.
    """

    title: str
    molecules: list[Molecule]
    editable: bool = False
    source_path: str = ""
    set_id: str = field(default_factory=lambda: uuid4().hex)
    source_set_id: str = ""

    @property
    def xyz_text(self) -> str:
        return structure_set_to_xyz_text(self.molecules)


def structure_set_to_xyz_text(molecules: list[Molecule] | tuple[Molecule, ...]) -> str:
    """Serialize structures as consecutive XYZ records in their current order."""

    return "".join(
        text if text.endswith("\n") else text + "\n"
        for text in (molecule_to_xyz_text(molecule) for molecule in molecules)
    )


def clone_as_editable_structure_set(source: StructureSet, *, title: str | None = None) -> StructureSet:
    """Create independent editable copies of every member in ``source``."""

    copied = [clone_as_editable_molecule(molecule) for molecule in source.molecules]
    for index, molecule in enumerate(copied, start=1):
        molecule.metadata["structure_set_frame_index"] = index
        molecule.metadata["editable_structure_set_copy"] = True
    return StructureSet(
        title=title or f"{source.title} - 編集用.xyz",
        molecules=copied,
        editable=True,
        source_path=source.source_path,
        source_set_id=source.set_id,
    )
