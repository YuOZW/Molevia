from __future__ import annotations

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.rendering.actor_registry import ActorRegistry
from molecule_editor.rendering.layers import SceneLayer, SceneLayerRegistry
from molecule_editor.rendering.scene_builder import (
    SceneActorBundle,
    compact_actors,
    molecule_scene_spec_from_state,
    sync_bundle_to_layers,
)


class FakeActor:
    def __init__(self) -> None:
        self.visible = True

    def SetVisibility(self, visible: bool) -> None:  # noqa: N802 - VTK-style test double
        self.visible = bool(visible)


class FakeRenderer:
    def __init__(self) -> None:
        self.added: list[object] = []
        self.added_2d: list[object] = []
        self.removed: list[object] = []

    def AddActor(self, actor: object) -> None:  # noqa: N802 - VTK-style test double
        self.added.append(actor)

    def AddActor2D(self, actor: object) -> None:  # noqa: N802 - VTK-style test double
        self.added_2d.append(actor)

    def RemoveViewProp(self, actor: object) -> None:  # noqa: N802 - VTK-style test double
        self.removed.append(actor)


def test_actor_registry_adds_removes_and_tracks_scene_layers() -> None:
    renderer = FakeRenderer()
    layers = SceneLayerRegistry()
    registry = ActorRegistry(renderer, layers)
    atom_actor = FakeActor()
    label_actor = FakeActor()

    registry.add_actor(atom_actor, layer=SceneLayer.MOLECULE)
    registry.add_actor(label_actor, layer=SceneLayer.LABEL, two_dimensional=True)

    assert renderer.added == [atom_actor]
    assert renderer.added_2d == [label_actor]
    assert registry.actors(SceneLayer.MOLECULE) == [atom_actor]
    assert layers.actors(SceneLayer.LABEL) == [label_actor]

    registry.remove_actor(atom_actor)

    assert renderer.removed == [atom_actor]
    assert registry.actors(SceneLayer.MOLECULE) == []
    assert layers.actors(SceneLayer.MOLECULE) == []


def test_scene_actor_bundle_syncs_semantic_layers() -> None:
    layers = SceneLayerRegistry()
    atom = FakeActor()
    bond = FakeActor()
    label = FakeActor()
    bundle = SceneActorBundle(
        molecule_actors=[atom],
        bond_actors=[bond],
        label_actors=[label],
    )

    sync_bundle_to_layers(bundle, layers)

    assert layers.actors(SceneLayer.MOLECULE) == [atom]
    assert layers.actors(SceneLayer.BOND) == [bond]
    assert layers.actors(SceneLayer.LABEL) == [label]
    assert layers.actors(SceneLayer.ORBITAL) == []


def test_compact_actors_drops_none_without_reordering() -> None:
    first = FakeActor()
    second = FakeActor()

    assert compact_actors([None, first, None, second]) == [first, second]


def test_molecule_scene_spec_captures_lightweight_render_state() -> None:
    mol = Molecule(
        name="water",
        path="water.xyz",
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.8, 0.0, 0.0)],
        bonds=[Bond(0, 1, 1.0)],
        metadata={"crystal_view": True},
    )

    spec = molecule_scene_spec_from_state(
        molecule=mol,
        display_mode="Ball and stick",
        color_mode="Default",
        style_mode="Default",
        bond_order_display_mode="Auto",
        atom_label_mode="Element",
        outline_emphasis_enabled=True,
    )

    assert spec.molecule_id == id(mol)
    assert spec.atom_count == 2
    assert spec.bond_count == 1
    assert spec.display_mode == "Ball and stick"
    assert spec.crystal_view is True
    assert spec.outline_emphasis_enabled is True
