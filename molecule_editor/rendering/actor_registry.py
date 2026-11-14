from __future__ import annotations

from collections import defaultdict
from typing import DefaultDict, Iterable, Optional

from molecule_editor.rendering.layers import SceneLayer, SceneLayerRegistry
from molecule_editor.utils.lazy_vtk import vtk


class ActorRegistry:
    """Own renderer add/remove operations for VTK props.

    This is intentionally small: Molevia still builds actors in the existing
    view code path, while this registry provides a single place to add/remove
    props and mirror semantic layer membership.  Later scene-builder work can
    replace the current actor construction without changing every renderer call.
    """

    def __init__(self, renderer: object, scene_layers: SceneLayerRegistry | None = None) -> None:
        self.renderer = renderer
        self.scene_layers = scene_layers
        self._actors_by_layer: DefaultDict[SceneLayer, list[object]] = defaultdict(list)
        self._layer_by_actor_id: dict[int, SceneLayer] = {}

    def add_actor(self, actor: Optional[object], *, layer: SceneLayer | None = None, two_dimensional: bool = False) -> None:
        if actor is None:
            return
        if two_dimensional and hasattr(self.renderer, "AddActor2D"):
            self.renderer.AddActor2D(actor)
        elif hasattr(self.renderer, "AddActor"):
            self.renderer.AddActor(actor)
        else:
            self.renderer.AddViewProp(actor)
        if layer is not None:
            self._remember(actor, layer)

    def add_many(self, actors: Iterable[Optional[object]], *, layer: SceneLayer | None = None) -> None:
        for actor in actors:
            self.add_actor(actor, layer=layer)

    def remove_actor(self, actor: Optional[object]) -> None:
        if actor is None:
            return
        try:
            self.renderer.RemoveViewProp(actor)
        except Exception:
            try:
                self.renderer.RemoveActor(actor)
            except Exception:
                return
        self._forget(actor)

    def remove_many(self, actors: Iterable[Optional[object]]) -> None:
        for actor in list(actors):
            self.remove_actor(actor)

    def clear_layer(self, layer: SceneLayer) -> None:
        self.remove_many(self._actors_by_layer.get(layer, []))
        self._actors_by_layer[layer].clear()
        if self.scene_layers is not None:
            self.scene_layers.clear_layer(layer)

    def replace_layer(self, layer: SceneLayer, actors: Iterable[Optional[object]]) -> None:
        self.clear_layer(layer)
        self.add_many(actors, layer=layer)

    def actors(self, layer: SceneLayer) -> list[object]:
        return list(self._actors_by_layer.get(layer, []))

    def reset_tracking(self) -> None:
        self._actors_by_layer.clear()
        self._layer_by_actor_id.clear()

    def _remember(self, actor: object, layer: SceneLayer) -> None:
        actor_id = id(actor)
        old_layer = self._layer_by_actor_id.get(actor_id)
        if old_layer is not None and old_layer is not layer:
            self._actors_by_layer[old_layer] = [item for item in self._actors_by_layer[old_layer] if id(item) != actor_id]
        if all(id(item) != actor_id for item in self._actors_by_layer[layer]):
            self._actors_by_layer[layer].append(actor)
        self._layer_by_actor_id[actor_id] = layer
        if self.scene_layers is not None:
            self.scene_layers.add_actor(layer, actor)  # type: ignore[arg-type]

    def _forget(self, actor: object) -> None:
        actor_id = id(actor)
        layer = self._layer_by_actor_id.pop(actor_id, None)
        if layer is not None:
            self._actors_by_layer[layer] = [item for item in self._actors_by_layer[layer] if id(item) != actor_id]
            if self.scene_layers is not None:
                self.scene_layers.remove_actor(layer, actor)  # type: ignore[arg-type]
