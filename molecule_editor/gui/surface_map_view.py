from __future__ import annotations

"""Viewport bridge for surface-map requests.

This module deliberately sits outside molecule_view.py so the concrete VTK view
stays below its architecture line-count guardrail.
"""

from molecule_editor.core.surface_map_workflow import MappedSurfaceDisplayRequest, SurfaceDisplayRequest
from molecule_editor.core.volume_analysis import cube_to_volume_grid
from molecule_editor.rendering.layers import SceneLayer
from molecule_editor.rendering.surface_colormap import make_colormapped_isosurface_actor
from molecule_editor.rendering.surface_display import make_scalar_isosurface_actors


def _replace_orbital_surface_actors(view, actors) -> None:  # noqa: ANN001
    view._remove_actors(view.mo_actors)
    view.mo_actors.clear()
    for actor in actors:
        view._add_actor(actor, SceneLayer.ORBITAL)
        view.mo_actors.append(actor)
    view._sync_scene_layers()
    view._render()


def display_surface_request(view, request: SurfaceDisplayRequest) -> None:  # noqa: ANN001
    actors = make_scalar_isosurface_actors(
        cube_to_volume_grid(request.cube),
        request.isovalue,
        request.opacity,
        show_positive=request.show_positive,
        show_negative=request.show_negative,
    )
    _replace_orbital_surface_actors(view, actors)


def display_mapped_surface_request(view, request: MappedSurfaceDisplayRequest) -> None:  # noqa: ANN001
    actors = []
    if request.show_positive:
        actors.append(
            make_colormapped_isosurface_actor(
                request.plan.surface_grid,
                request.plan.color_grid,
                request.isovalue,
                request.plan.settings,
                opacity=request.opacity,
            )
        )
    if request.show_negative:
        actors.append(
            make_colormapped_isosurface_actor(
                request.plan.surface_grid,
                request.plan.color_grid,
                -request.isovalue,
                request.plan.settings,
                opacity=request.opacity,
            )
        )
    _replace_orbital_surface_actors(view, actors)
