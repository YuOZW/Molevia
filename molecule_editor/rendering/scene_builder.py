from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional

from molecule_editor.rendering.layers import SceneLayer, SceneLayerRegistry


@dataclass(frozen=True)
class MoleculeSceneSpec:
    """Render-state snapshot used as a stable scene-builder input.

    Version 1.1.42 introduces this as a light-weight contract only.  Actor
    construction still happens in ``VTKMoleculeView``; later refactoring can
    move builders behind this spec without changing call sites again.
    """

    molecule_id: int | None
    atom_count: int = 0
    bond_count: int = 0
    display_mode: str = ""
    color_mode: str = ""
    style_mode: str = ""
    bond_order_display_mode: str = ""
    atom_label_mode: str = ""
    outline_emphasis_enabled: bool = False
    crystal_view: bool = False


@dataclass
class SceneActorBundle:
    """Actor bundle grouped by semantic scene layer."""

    molecule_actors: list[object] = field(default_factory=list)
    bond_actors: list[object] = field(default_factory=list)
    crystal_cell_actors: list[object] = field(default_factory=list)
    interaction_actors: list[object] = field(default_factory=list)
    selection_actors: list[object] = field(default_factory=list)
    label_actors: list[object] = field(default_factory=list)
    orbital_actors: list[object] = field(default_factory=list)
    force_actors: list[object] = field(default_factory=list)

    def by_layer(self) -> Mapping[SceneLayer, list[object]]:
        return {
            SceneLayer.MOLECULE: self.molecule_actors,
            SceneLayer.BOND: self.bond_actors,
            SceneLayer.CRYSTAL_CELL: self.crystal_cell_actors,
            SceneLayer.INTERACTION: self.interaction_actors,
            SceneLayer.SELECTION: self.selection_actors,
            SceneLayer.LABEL: self.label_actors,
            SceneLayer.ORBITAL: self.orbital_actors,
            SceneLayer.FORCE: self.force_actors,
        }


def compact_actors(actors: Iterable[Optional[object]]) -> list[object]:
    return [actor for actor in actors if actor is not None]


def sync_bundle_to_layers(bundle: SceneActorBundle, scene_layers: SceneLayerRegistry) -> None:
    for layer, actors in bundle.by_layer().items():
        scene_layers.set_actors(layer, actors)  # type: ignore[arg-type]


def molecule_scene_spec_from_state(
    *,
    molecule: object | None,
    display_mode: str,
    color_mode: str,
    style_mode: str,
    bond_order_display_mode: str,
    atom_label_mode: str,
    outline_emphasis_enabled: bool,
) -> MoleculeSceneSpec:
    atoms = getattr(molecule, "atoms", []) if molecule is not None else []
    bonds = getattr(molecule, "bonds", []) if molecule is not None else []
    metadata = getattr(molecule, "metadata", {}) or {}
    return MoleculeSceneSpec(
        molecule_id=id(molecule) if molecule is not None else None,
        atom_count=len(atoms),
        bond_count=len(bonds),
        display_mode=str(display_mode),
        color_mode=str(color_mode),
        style_mode=str(style_mode),
        bond_order_display_mode=str(bond_order_display_mode),
        atom_label_mode=str(atom_label_mode),
        outline_emphasis_enabled=bool(outline_emphasis_enabled),
        crystal_view=bool(metadata.get("crystal_view")),
    )
