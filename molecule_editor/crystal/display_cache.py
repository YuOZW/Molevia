from __future__ import annotations

from typing import Any, Dict

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.models import CrystalStructure

DISPLAY_MOLECULE_CACHE_KEY = "_crystal_display_molecule_cache_1_1_123"


def display_cache_dict(crystal: CrystalStructure) -> Dict[str, Molecule]:
    cache = crystal.metadata.get(DISPLAY_MOLECULE_CACHE_KEY)
    if not isinstance(cache, dict):
        cache = {}
        crystal.metadata[DISPLAY_MOLECULE_CACHE_KEY] = cache
    return cache  # type: ignore[return-value]


def display_cache_key(kind: str, mode: str, *, color_by_molecule: bool) -> str:
    return f"{kind}:{mode}:color{1 if bool(color_by_molecule) else 0}"


def _copy_metadata_value(value: Any) -> Any:
    if isinstance(value, list):
        return [dict(item) if isinstance(item, dict) else item for item in value]
    if isinstance(value, tuple):
        return tuple(dict(item) if isinstance(item, dict) else item for item in value)
    if isinstance(value, dict):
        return dict(value)
    return value


def clone_cached_display_molecule(template: Molecule, *, cache_hit: bool) -> Molecule:
    atoms = [Atom(atom.symbol, atom.x, atom.y, atom.z, atom.charge) for atom in template.atoms]
    bonds = [Bond(bond.i, bond.j, bond.order) for bond in template.bonds]
    metadata = {key: _copy_metadata_value(value) for key, value in template.metadata.items()}
    metadata["crystal_display_cache_hit"] = bool(cache_hit)
    return Molecule(
        name=template.name,
        path=template.path,
        atoms=atoms,
        bonds=bonds,
        cube=template.cube,
        source_format=template.source_format,
        comment=template.comment,
        read_only=template.read_only,
        metadata=metadata,
        modified=template.modified,
    )
