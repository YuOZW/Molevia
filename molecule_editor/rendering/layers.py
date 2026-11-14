from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional

from molecule_editor.utils.lazy_vtk import vtk


class SceneLayer(str, Enum):
    MOLECULE = "molecule"
    BOND = "bond"
    LABEL = "label"
    MEASUREMENT = "measurement"
    CRYSTAL_CELL = "crystal_cell"
    INTERACTION = "interaction"
    SURFACE = "surface"
    ELLIPSOID = "ellipsoid"
    OVERLAY = "overlay"
    SELECTION = "selection"
    ORBITAL = "orbital"
    FORCE = "force"


@dataclass
class SceneLayerState:
    name: SceneLayer
    actors: List[vtk.vtkProp] = field(default_factory=list)
    visible: bool = True

    def set_visible(self, visible: bool) -> None:
        self.visible = bool(visible)
        for actor in list(self.actors):
            if actor is not None:
                actor.SetVisibility(self.visible)


class SceneLayerRegistry:
    """Small actor registry used as a stable future extension point.

    It intentionally does not own VTK renderer add/remove operations yet.  The
    existing renderer code remains unchanged; this registry mirrors the current
    actors by semantic layer so future Mercury/Chemcraft overlays can be added
    or toggled without searching every rendering list manually.
    """

    def __init__(self) -> None:
        self._states: Dict[SceneLayer, SceneLayerState] = {
            layer: SceneLayerState(layer) for layer in SceneLayer
        }

    def set_actors(self, layer: SceneLayer, actors: Iterable[Optional[vtk.vtkProp]]) -> None:
        state = self._states[layer]
        state.actors = [actor for actor in actors if actor is not None]
        state.set_visible(state.visible)

    def add_actor(self, layer: SceneLayer, actor: Optional[vtk.vtkProp]) -> None:
        if actor is None:
            return
        state = self._states[layer]
        if actor not in state.actors:
            state.actors.append(actor)
        actor.SetVisibility(state.visible)

    def remove_actor(self, layer: SceneLayer, actor: Optional[vtk.vtkProp]) -> None:
        if actor is None:
            return
        state = self._states[layer]
        actor_id = id(actor)
        state.actors = [item for item in state.actors if id(item) != actor_id]

    def clear_layer(self, layer: SceneLayer) -> None:
        self._states[layer].actors.clear()

    def set_visible(self, layer: SceneLayer, visible: bool) -> None:
        self._states[layer].set_visible(bool(visible))

    def is_visible(self, layer: SceneLayer) -> bool:
        return bool(self._states[layer].visible)

    def actors(self, layer: SceneLayer) -> List[vtk.vtkProp]:
        return list(self._states[layer].actors)

    def clear_all(self) -> None:
        for state in self._states.values():
            state.actors.clear()
