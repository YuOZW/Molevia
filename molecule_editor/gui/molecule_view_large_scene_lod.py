from __future__ import annotations

from molecule_editor.core.performance import perf_event, perf_traced_method
from molecule_editor.core.startup_trace import startup_mark
from molecule_editor.rendering.layers import SceneLayer
from molecule_editor.rendering.lod_actors import build_interactive_bond_lod_actor
from molecule_editor.utils.lazy_vtk import vtk


def _make_batched_bond_actor_result(*args, **kwargs):
    from molecule_editor.rendering.bonds import make_batched_bond_actor_result

    return make_batched_bond_actor_result(*args, **kwargs)


def _make_batched_bond_silhouette_actor(*args, **kwargs):
    from molecule_editor.rendering.bonds import make_batched_bond_silhouette_actor

    return make_batched_bond_silhouette_actor(*args, **kwargs)


class LargeSceneRenderLodMixin:
    """Rendering helpers for static large crystal/packing LOD.

    The policy object is created by ``VTKMoleculeView.refresh_scene()``.  This
    mixin keeps the heavier bond-rendering branch outside the main view module so
    the line-count guard stays useful while the large-scene path evolves.
    """


    def set_large_scene_full_quality(self, enabled: bool = True) -> None:
        """Switch the current large structure between preview and requested quality."""
        if self.molecule is None:
            return
        metadata = self.molecule.metadata
        enabled = bool(enabled)
        metadata["_molevia_large_scene_full_quality"] = enabled
        metadata.pop("_molevia_full_quality_ready", None)
        if enabled:
            startup_mark(
                "full_quality_requested",
                atom_count=len(self.molecule.atoms),
                bond_count=len(self.molecule.bonds),
            )
            startup_mark(
                "full_quality_started",
                atom_count=len(self.molecule.atoms),
                bond_count=len(self.molecule.bonds),
            )
        self.refresh_scene(reset_camera=False)

    @perf_traced_method("gui.molecule_view.build_bonds")
    def _build_bonds(self) -> None:
        if self.molecule is None:
            return
        if getattr(self, "crystal_figure_presentation", None) is not None:
            from molecule_editor.gui.molecule_view_figure import build_figure_bonds

            build_figure_bonds(self)
            return
        policy = getattr(self, "_large_scene_lod_policy", None)
        large_enabled = bool(policy is not None and policy.enabled)
        effective_bond_order_mode = (
            policy.bond_order_display_mode if large_enabled and policy is not None else self.bond_order_display_mode
        )
        effective_display_mode = (
            policy.display_mode_override if large_enabled and policy is not None and policy.display_mode_override else self.display_mode
        )
        bond_tube_sides_override = policy.bond_tube_sides_override if large_enabled and policy is not None else None
        perf_event(
            "gui.molecule_view.build_bonds_policy",
            large_scene_lod_enabled=large_enabled,
            atom_count=len(self.molecule.atoms),
            bond_count=len(self.molecule.bonds),
            display_mode=self.display_mode,
            effective_display_mode=effective_display_mode,
            style_mode=self.style_mode,
            requested_bond_order_display_mode=self.bond_order_display_mode,
            effective_bond_order_display_mode=effective_bond_order_mode,
            bond_tube_sides_override=bond_tube_sides_override,
            outline_enabled=bool(self.outline_emphasis_enabled),
            outline_effective=bool(not large_enabled or (policy is not None and policy.outline_emphasis_enabled)),
        )
        self.bond_geometry_polydata = None
        self.bond_geometry_n_lines = 0
        self._bond_geometry_effective_order_mode = effective_bond_order_mode
        self._bond_geometry_effective_display_mode = effective_display_mode
        bond_result = _make_batched_bond_actor_result(
            self.molecule,
            effective_display_mode,
            self.color_mode,
            self.style_mode,
            effective_bond_order_mode,
            bond_tube_sides_override=bond_tube_sides_override,
        )
        if bond_result is not None:
            actor = bond_result.actor
            self.bond_geometry_polydata = bond_result.polydata
            self.bond_geometry_n_lines = int(bond_result.n_lines)
            self.bond_geometry_use_tubes = bool(getattr(bond_result, "use_tubes", False))
            self._bond_geometry_use_tubes = self.bond_geometry_use_tubes
            self._add_actor(actor, SceneLayer.BOND)
            self.bond_actors.append(actor)

        build_interactive_actor = not large_enabled or (policy is not None and policy.build_interactive_bond_actor)
        if build_interactive_actor:
            interactive_actor = build_interactive_bond_lod_actor(
                self.molecule,
                display_mode=effective_display_mode,
                color_mode=self.color_mode,
                style_mode=self.style_mode,
                bond_order_display_mode=effective_bond_order_mode,
                source_polydata=self.bond_geometry_polydata,
                source_n_lines=self.bond_geometry_n_lines,
            )
            if interactive_actor is not None:
                self._add_actor(interactive_actor, SceneLayer.BOND)
                self.interactive_bond_actors.append(interactive_actor)
        elif large_enabled:
            perf_event(
                "gui.molecule_view.large_scene_lod_interactive_bond_actor_skipped",
                atom_count=len(self.molecule.atoms),
                bond_count=len(self.molecule.bonds),
            )

        if not self.outline_emphasis_enabled or bond_result is None or (large_enabled and not policy.outline_emphasis_enabled):
            return
        if bond_result.use_tubes:
            from molecule_editor.rendering.outlines import apply_tube_outline

            if apply_tube_outline(bond_result.actor):
                for actor in self.interactive_bond_actors:
                    apply_tube_outline(actor)
                return
        if not large_enabled:
            outline_actor = _make_batched_bond_silhouette_actor(
                self.molecule,
                effective_display_mode,
                self.renderer.GetActiveCamera(),
                style=self.style_mode,
                bond_order_display_mode=effective_bond_order_mode,
                source_polydata=self.bond_geometry_polydata,
                source_n_lines=self.bond_geometry_n_lines,
            )
            if outline_actor is not None:
                outline_actor.SetVisibility(not self._outline_temporarily_hidden)
                self._add_actor(outline_actor, SceneLayer.BOND)
                self.bond_actors.append(outline_actor)
                self.bond_outline_actors.append(outline_actor)
