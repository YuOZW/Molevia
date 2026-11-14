from __future__ import annotations

from pathlib import Path

from molecule_editor.rendering.actor_registry import ActorRegistry
from molecule_editor.rendering.layers import SceneLayer, SceneLayerRegistry


class FakeActor:
    def __init__(self) -> None:
        self.visible = True

    def SetVisibility(self, visible: bool) -> None:  # noqa: N802
        self.visible = bool(visible)


class FakeRendererWithoutActor2D:
    def __init__(self) -> None:
        self.added: list[object] = []
        self.removed: list[object] = []

    def AddActor(self, actor: object) -> None:  # noqa: N802
        self.added.append(actor)

    def RemoveViewProp(self, actor: object) -> None:  # noqa: N802
        self.removed.append(actor)


def test_actor_registry_falls_back_for_2d_label_actor_without_addactor2d() -> None:
    renderer = FakeRendererWithoutActor2D()
    layers = SceneLayerRegistry()
    registry = ActorRegistry(renderer, layers)
    actor = FakeActor()

    registry.add_actor(actor, layer=SceneLayer.LABEL, two_dimensional=True)

    assert renderer.added == [actor]
    assert registry.actors(SceneLayer.LABEL) == [actor]
    assert layers.actors(SceneLayer.LABEL) == [actor]

    registry.remove_actor(actor)

    assert renderer.removed == [actor]
    assert registry.actors(SceneLayer.LABEL) == []
    assert layers.actors(SceneLayer.LABEL) == []


def test_label_builder_uses_actor_registry_contract_instead_of_renderer_addactor2d() -> None:
    source = (
        Path(__file__).resolve().parents[1]
        / "molecule_editor"
        / "gui"
        / "molecule_view_labels_export.py"
    ).read_text(encoding="utf-8")

    build_body = source.split("def _build_labels_impl", 1)[1].split("def refresh_labels", 1)[0]
    assert "self._add_actor2d(item.actor, layer=SceneLayer.LABEL)" in build_body
    assert "self.renderer.AddActor2D(" not in build_body
