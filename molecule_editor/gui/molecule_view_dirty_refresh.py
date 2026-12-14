from __future__ import annotations

from typing import Any

from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.rendering.dirty_refresh import DirtyRefreshFlags, dirty_refresh_action_names
from molecule_editor.utils.lazy_numpy import np


def _numpy_to_vtk(*args: Any, **kwargs: Any) -> Any:
    from vtkmodules.util import numpy_support

    return numpy_support.numpy_to_vtk(*args, **kwargs)


def _atom_color_u8(*args: Any, **kwargs: Any) -> tuple[int, int, int]:
    from molecule_editor.rendering.styles import atom_color_u8

    return atom_color_u8(*args, **kwargs)


def _apply_atom_material_style(*args: Any, **kwargs: Any) -> None:
    from molecule_editor.rendering.styles import apply_atom_material_style

    apply_atom_material_style(*args, **kwargs)


def _apply_bond_actor_style(*args: Any, **kwargs: Any) -> None:
    from molecule_editor.rendering.bonds import _apply_bond_actor_style

    _apply_bond_actor_style(*args, **kwargs)


def _vtk_unsigned_char() -> int:
    from molecule_editor.utils.lazy_vtk import vtk

    return vtk.VTK_UNSIGNED_CHAR


class DirtyRefreshMixin:
    """Fine-grained refresh dispatch for non-topology scene changes."""

    def full_refresh_scene(self, reset_camera: bool = False) -> None:
        return self.refresh_scene(reset_camera=reset_camera)

    def request_render(self) -> None:
        with perf_span("gui.molecule_view.request_render"):
            self._render(source="request_render")

    def request_dirty_refresh(
        self,
        flags: DirtyRefreshFlags,
        *,
        reset_camera: bool = False,
        render: bool = True,
        source: str = "dirty_refresh",
    ) -> bool:
        actions = dirty_refresh_action_names(flags)
        perf_event(
            "gui.molecule_view.dirty_refresh_dispatch",
            source=source,
            actions=",".join(actions),
            reset_camera=reset_camera,
            render=render,
            geometry_dirty=flags.geometry_dirty,
            topology_dirty=flags.topology_dirty,
            style_dirty=flags.style_dirty,
            color_dirty=flags.color_dirty,
            label_dirty=flags.label_dirty,
            selection_dirty=flags.selection_dirty,
            crystal_dirty=flags.crystal_dirty,
            orbital_dirty=flags.orbital_dirty,
            camera_dirty=flags.camera_dirty,
        )
        if not actions:
            return True
        if "full_refresh" in actions:
            self.full_refresh_scene(reset_camera=reset_camera)
            return True
        for action in actions:
            if action == "geometry":
                if not self.refresh_geometry_only(render=False, source=source):
                    self.full_refresh_scene(reset_camera=reset_camera)
                    return False
            elif action == "style":
                if not self.refresh_style(render=False, source=source):
                    self.full_refresh_scene(reset_camera=reset_camera)
                    return False
            elif action == "colors":
                if not self.refresh_colors(render=False, source=source):
                    self.full_refresh_scene(reset_camera=reset_camera)
                    return False
            elif action == "labels":
                self.refresh_labels_only(render=False, source=source)
            elif action == "selection":
                self.refresh_selection(render=False, emit=False, source=source)
            elif action == "crystal_overlay":
                self.refresh_crystal_overlay(render=False, source=source)
            elif action == "orbital":
                self.refresh_orbital(render=False, source=source)
            elif action == "camera":
                self._update_zoom_limits()
        self._sync_scene_layers()
        if render:
            self.request_render()
        return True

    def _update_atom_color_array_for_dirty_refresh(self) -> bool:
        if getattr(self, "crystal_figure_presentation", None) is not None:
            return False
        mol = getattr(self, "molecule", None)
        poly = getattr(self, "atom_polydata", None)
        if mol is None or poly is None:
            return False
        n_atoms = len(getattr(mol, "atoms", []) or [])
        point_data = poly.GetPointData() if hasattr(poly, "GetPointData") else None
        if point_data is None or n_atoms <= 0:
            return False
        metadata_colors = getattr(mol, "metadata", {}).get("atom_colors_u8") if hasattr(mol, "metadata") else None
        if metadata_colors is not None:
            try:
                arr = np.asarray(metadata_colors, dtype=np.uint8)
                if arr.shape == (n_atoms, 3):
                    colors = arr
                else:
                    colors = np.asarray([_atom_color_u8(atom.symbol, self.color_mode, self.style_mode) for atom in mol.atoms], dtype=np.uint8)
            except Exception:
                colors = np.asarray([_atom_color_u8(atom.symbol, self.color_mode, self.style_mode) for atom in mol.atoms], dtype=np.uint8)
        else:
            colors = np.asarray([_atom_color_u8(atom.symbol, self.color_mode, self.style_mode) for atom in mol.atoms], dtype=np.uint8)
        colors = np.ascontiguousarray(colors, dtype=np.uint8)
        vtk_colors = _numpy_to_vtk(colors, deep=True, array_type=_vtk_unsigned_char())
        vtk_colors.SetName("colors")
        vtk_colors.SetNumberOfComponents(3)
        point_data.SetScalars(vtk_colors)
        poly.Modified()
        return True

    def _apply_actor_materials_for_dirty_refresh(self) -> None:
        from molecule_editor.rendering.outlines import sync_outline_material

        atom_actor = getattr(self, "atom_actor", None)
        if atom_actor is not None:
            prop = atom_actor.GetProperty()
            _apply_atom_material_style(prop, atom_actor, self.style_mode)
            sync_outline_material(atom_actor)
            mapper = atom_actor.GetMapper() if hasattr(atom_actor, "GetMapper") else None
            if mapper is not None and hasattr(mapper, "Modified"):
                mapper.Modified()
        use_tubes = bool(getattr(self, "bond_geometry_use_tubes", getattr(self, "_bond_geometry_use_tubes", True)))
        outline_actor_ids = {id(actor) for actor in (getattr(self, "bond_outline_actors", []) or [])}
        bonds = list(getattr(self, "bond_actors", []) or [])
        bonds.extend(getattr(self, "interactive_bond_actors", []) or [])
        for actor in bonds:
            if actor is None or id(actor) in outline_actor_ids:
                continue
            prop = actor.GetProperty()
            _apply_bond_actor_style(actor, prop, self.display_mode, self.color_mode, self.style_mode, use_tubes)
            sync_outline_material(actor)

    def refresh_colors(self, *, render: bool = True, source: str = "color_change") -> bool:
        mol = getattr(self, "molecule", None)
        with perf_span(
            "gui.molecule_view.refresh_colors",
            source=source,
            atom_count=len(getattr(mol, "atoms", []) or []) if mol is not None else 0,
        ):
            if mol is None:
                return True
            if not self._update_atom_color_array_for_dirty_refresh():
                perf_event("gui.molecule_view.refresh_colors_fallback", source=source, reason="atom_color_array_update_failed")
                return False
            self._apply_actor_materials_for_dirty_refresh()
            self._sync_scene_layers()
            self._record_full_geometry_refresh_signature()
            if render:
                self.request_render()
            return True

    def refresh_style(self, *, render: bool = True, source: str = "style_change") -> bool:
        with perf_span("gui.molecule_view.refresh_style", source=source, style_mode=getattr(self, "style_mode", "")):
            ok = self.refresh_colors(render=False, source=source)
            if not ok:
                return False
            if render:
                self.request_render()
            return True

    def refresh_selection(self, *, render: bool = True, emit: bool = False, source: str = "selection_change") -> None:
        with perf_span(
            "gui.molecule_view.refresh_selection",
            source=source,
            selection_count=len(getattr(self, "selected_atoms", []) or []),
        ):
            self._remove_actors(getattr(self, "selection_actors", []) or [])
            self.selection_actors.clear()
            self._build_selection_highlights()
            self._sync_scene_layers()
            if render:
                self.request_render()
            if emit:
                self.selection_changed.emit()

    def refresh_labels_only(self, *, render: bool = True, source: str = "label_change") -> None:
        with perf_span("gui.molecule_view.refresh_labels_only", source=source, atom_label_mode=getattr(self, "atom_label_mode", "")):
            old_render = getattr(self, "_suppress_dirty_label_render", False)
            self._suppress_dirty_label_render = not render
            try:
                self.refresh_labels()
            finally:
                self._suppress_dirty_label_render = old_render
            self._sync_scene_layers()

    def refresh_crystal_overlay(self, *, render: bool = True, source: str = "crystal_overlay_change") -> None:
        categories = set(getattr(self, "_crystal_overlay_dirty_categories", set()) or set())
        with perf_span(
            "gui.molecule_view.refresh_crystal_overlay",
            source=source,
            categories=",".join(sorted(categories)) if categories else "all",
        ):
            if not hasattr(self, "_refresh_crystal_overlay_categories"):
                self._remove_actors(getattr(self, "crystal_overlay_actors", []) or [])
                self.crystal_overlay_actors.clear()
                self._build_crystal_overlays()
            else:
                self._refresh_crystal_overlay_categories(categories or None)
            if hasattr(self, "_crystal_overlay_dirty_categories"):
                if categories:
                    self._crystal_overlay_dirty_categories.difference_update(categories)
                else:
                    self._crystal_overlay_dirty_categories.clear()
            self._sync_scene_layers()
            if render:
                self.request_render()

    def refresh_orbital(self, *, render: bool = True, source: str = "orbital_change") -> None:
        with perf_span("gui.molecule_view.refresh_orbital", source=source):
            self.refresh_mo_display(render=render)
