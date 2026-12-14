from __future__ import annotations

from itertools import combinations
import os
from typing import Optional, Sequence

from molecule_editor.utils.lazy_numpy import np
from molecule_editor.utils.lazy_vtk import vtk
from molecule_editor.rendering.layers import SceneLayer
from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.rendering.dirty_refresh import DirtyRefreshFlags
from molecule_editor.rendering.crystal_overlay_actors import (
    build_crystal_cell_actor,
    build_miller_plane_actor,
    build_thermal_ellipsoid_actor,
    build_thermal_ellipsoid_cross_lines_actor,
    build_thermal_ellipsoid_outline_actor,
    make_line_actor,
    set_actor_non_pickable,
)


CRYSTAL_OVERLAY_CATEGORIES = (
    "interactions",
    "ellipsoid",
    "miller_plane",
    "void",
    "polyhedra",
    "morphology",
)


class CrystalOverlayMixin:
    def _crystal_ellipsoid_replaces_atom_spheres(self) -> bool:
            if getattr(self, "crystal_figure_presentation", None) is not None:
                return False
            molecule = getattr(self, "molecule", None)
            metadata = getattr(molecule, "metadata", {}) or {}
            return bool(
                molecule is not None
                and metadata.get("crystal_view")
                and getattr(self, "crystal_ellipsoid_visible", False)
            )

    def _sync_crystal_atom_visibility(self) -> None:
            replace_spheres = self._crystal_ellipsoid_replaces_atom_spheres()
            atom_actor = getattr(self, "atom_actor", None)
            if atom_actor is not None:
                atom_actor.SetVisibility(not replace_spheres)
            atom_outline = getattr(self, "atom_outline_actor", None)
            if atom_outline is not None:
                atom_outline.SetVisibility(
                    not replace_spheres and not getattr(self, "_outline_temporarily_hidden", False)
                )

    def _sync_crystal_outline_visibility(self, visible: bool) -> None:
            replace_spheres = self._crystal_ellipsoid_replaces_atom_spheres()
            atom_outline = getattr(self, "atom_outline_actor", None)
            if atom_outline is not None:
                atom_outline.SetVisibility(bool(visible) and not replace_spheres)
            ellipsoid_outline = getattr(self, "crystal_ellipsoid_outline_actor", None)
            if ellipsoid_outline is not None:
                ellipsoid_outline.SetVisibility(bool(visible) and replace_spheres)

    def _init_crystal_overlay_cache(self) -> None:
            self._crystal_overlay_category_actors: dict[str, list[object]] = {category: [] for category in CRYSTAL_OVERLAY_CATEGORIES}
            self._crystal_overlay_actor_cache: dict[str, tuple[tuple[object, ...], list[object]]] = {}
            self._crystal_overlay_dirty_categories: set[str] = set()
            self._crystal_overlay_build_category: str | None = None
            self.crystal_ellipsoid_outline_actor = None
            self.crystal_ellipsoid_cross_lines_actor = None
            self._crystal_highlight_actors = []
            self._crystal_overlay_refresh_pending_source = "crystal_overlay_change"
            self._crystal_overlay_slice_queue: list[str] = []
            self._crystal_overlay_slice_source = "crystal_overlay_change"
            self._crystal_overlay_slice_render = True

    def _clear_crystal_overlay_actor_cache(self, *, clear_global: bool = True) -> None:
            self._crystal_overlay_actor_cache = {}
            self._crystal_overlay_category_actors = {category: [] for category in CRYSTAL_OVERLAY_CATEGORIES}
            self._crystal_overlay_dirty_categories = set()
            self._crystal_overlay_build_category = None
            self.crystal_ellipsoid_outline_actor = None
            self.crystal_ellipsoid_cross_lines_actor = None
            self._crystal_overlay_slice_queue = []
            self._crystal_highlight_actors = []
            if clear_global:
                self.crystal_overlay_actors.clear()

    def _normalize_crystal_overlay_categories(self, categories: object | None = None) -> set[str]:
            if categories is None:
                return set(CRYSTAL_OVERLAY_CATEGORIES)
            if isinstance(categories, str):
                values = {categories}
            else:
                try:
                    values = {str(item) for item in categories}  # type: ignore[union-attr]
                except TypeError:
                    values = {str(categories)}
            return {item for item in values if item in CRYSTAL_OVERLAY_CATEGORIES}

    def _mark_crystal_overlay_categories_dirty(self, categories: object | None = None) -> None:
            if not hasattr(self, "_crystal_overlay_dirty_categories"):
                self._init_crystal_overlay_cache()
            self._crystal_overlay_dirty_categories.update(self._normalize_crystal_overlay_categories(categories))

    def _request_crystal_overlay_category_refresh(self, categories: object | None, *, source: str) -> None:
            self._mark_crystal_overlay_categories_dirty(categories)
            self._crystal_overlay_refresh_pending_source = str(source or "crystal_overlay_change")
            timer = getattr(self, "_crystal_overlay_refresh_timer", None)
            if timer is not None and hasattr(timer, "start"):
                try:
                    if hasattr(timer, "isActive") and timer.isActive():
                        return
                    timer.start(0)
                    return
                except Exception:
                    pass
            self.request_dirty_refresh(DirtyRefreshFlags(crystal_dirty=True), source=source)

    def _flush_deferred_crystal_overlay_refresh(self) -> None:
            source = str(getattr(self, "_crystal_overlay_refresh_pending_source", "crystal_overlay_change") or "crystal_overlay_change")
            categories = set(getattr(self, "_crystal_overlay_dirty_categories", set()) or set()) or set(CRYSTAL_OVERLAY_CATEGORIES)
            starter = getattr(self, "_start_crystal_overlay_sliced_refresh", None)
            if callable(starter):
                try:
                    if starter(categories, source=source, render=True):
                        return
                except Exception:
                    pass
            self.request_dirty_refresh(DirtyRefreshFlags(crystal_dirty=True), source=source)

    def settle_crystal_figure_rendering(self) -> None:
            categories = self._crystal_overlay_dirty_categories | set(self._crystal_overlay_slice_queue)
            self._crystal_overlay_refresh_timer.stop()
            self._crystal_overlay_slice_timer.stop()
            self._crystal_overlay_slice_queue.clear()
            if categories:
                self._refresh_crystal_overlay_categories(categories)
                self._crystal_overlay_dirty_categories.difference_update(categories)
                self._sync_scene_layers()
            self._update_label_positions()

    def _crystal_overlay_slice_interval_ms(self) -> int:
            raw = os.environ.get("MOLEVIA_CRYSTAL_OVERLAY_SLICE_INTERVAL_MS", "0")
            try:
                value = int(float(raw))
            except Exception:
                value = 0
            return max(0, min(250, value))

    def _start_crystal_overlay_sliced_refresh(self, categories: object | None, *, source: str, render: bool = True) -> bool:
            timer = getattr(self, "_crystal_overlay_slice_timer", None)
            if timer is None or not hasattr(timer, "start"):
                return False
            if not hasattr(self, "_crystal_overlay_actor_cache"):
                self._init_crystal_overlay_cache()
            normalized = self._normalize_crystal_overlay_categories(categories) or set(CRYSTAL_OVERLAY_CATEGORIES)
            if not normalized:
                return False
            existing = set(getattr(self, "_crystal_overlay_slice_queue", []) or [])
            merged = existing | set(normalized)
            self._crystal_overlay_slice_queue = [category for category in CRYSTAL_OVERLAY_CATEGORIES if category in merged]
            self._crystal_overlay_slice_source = str(source or "crystal_overlay_change")
            self._crystal_overlay_slice_render = bool(render)
            perf_event(
                "gui.molecule_view.crystal_overlay_sliced_refresh_start",
                source=self._crystal_overlay_slice_source,
                categories=",".join(self._crystal_overlay_slice_queue),
                queued_category_count=len(self._crystal_overlay_slice_queue),
            )
            try:
                if hasattr(timer, "isActive") and timer.isActive():
                    return True
            except Exception:
                pass
            timer.start(0)
            return True

    def _process_next_crystal_overlay_slice(self) -> None:
            queue = list(getattr(self, "_crystal_overlay_slice_queue", []) or [])
            if not queue:
                return
            category = queue.pop(0)
            self._crystal_overlay_slice_queue = queue
            source = str(getattr(self, "_crystal_overlay_slice_source", "crystal_overlay_change") or "crystal_overlay_change")
            remaining = len(queue)
            with perf_span(
                "gui.molecule_view.crystal_overlay_sliced_update",
                source=source,
                category=category,
                remaining_category_count=remaining,
            ):
                self._refresh_crystal_overlay_category(category)
            if hasattr(self, "_crystal_overlay_dirty_categories"):
                self._crystal_overlay_dirty_categories.discard(category)
            try:
                self._sync_scene_layers()
            except Exception:
                pass
            if bool(getattr(self, "_crystal_overlay_slice_render", True)):
                try:
                    self.request_render()
                except Exception:
                    try:
                        self._render()
                    except Exception:
                        pass
            perf_event(
                "gui.molecule_view.crystal_overlay_sliced_update_done",
                source=source,
                category=category,
                remaining_category_count=remaining,
                cache_entries=len(getattr(self, "_crystal_overlay_actor_cache", {}) or {}),
            )
            timer = getattr(self, "_crystal_overlay_slice_timer", None)
            if queue and timer is not None and hasattr(timer, "start"):
                timer.start(self._crystal_overlay_slice_interval_ms())
            else:
                perf_event("gui.molecule_view.crystal_overlay_sliced_refresh_complete", source=source)

    def set_crystal_cell_visible(self, visible: bool) -> None:
            self.crystal_cell_visible = bool(visible)
            self.scene_layers.set_visible(SceneLayer.CRYSTAL_CELL, self.crystal_cell_visible)
            self._render()

    def set_crystal_interaction_layer(self, layer: str, visible: bool) -> None:
            key = str(layer)
            if key == "hbond":
                self.crystal_hbond_visible = bool(visible)
            elif key == "short_contact":
                self.crystal_short_contact_visible = bool(visible)
            elif key == "halogen":
                self.crystal_halogen_visible = bool(visible)
            elif key == "pi":
                self.crystal_pi_visible = bool(visible)
            elif key == "ch_pi":
                self.crystal_ch_pi_visible = bool(visible)
            self._request_crystal_overlay_category_refresh("interactions", source="set_crystal_interaction_layer")

    def set_crystal_custom_contacts(self, contacts: Sequence[dict], visible: bool = True) -> None:
            self.crystal_custom_contacts = [dict(item) for item in contacts]
            self.crystal_custom_contact_visible = bool(visible)
            if self.molecule is not None:
                self.molecule.metadata["crystal_custom_contacts"] = self.crystal_custom_contacts
            self._request_crystal_overlay_category_refresh("interactions", source="set_crystal_custom_contacts")

    def clear_crystal_custom_contacts(self) -> None:
            self.crystal_custom_contacts = []
            self.crystal_custom_contact_visible = False
            if self.molecule is not None:
                self.molecule.metadata.pop("crystal_custom_contacts", None)
            self._request_crystal_overlay_category_refresh("interactions", source="clear_crystal_custom_contacts")

    def set_crystal_highlight_contacts(self, contacts: Sequence[dict], visible: bool = True) -> None:
            self.crystal_highlight_contacts = [dict(item) for item in contacts]
            self.crystal_highlight_contact_visible = bool(visible)
            if self.molecule is not None:
                self.molecule.metadata["crystal_highlight_contacts"] = self.crystal_highlight_contacts
            self._request_crystal_overlay_category_refresh("interactions", source="set_crystal_highlight_contacts")

    def clear_crystal_highlight_contacts(self) -> None:
            self.crystal_highlight_contacts = []
            self.crystal_highlight_contact_visible = False
            if self.molecule is not None:
                self.molecule.metadata.pop("crystal_highlight_contacts", None)
            self._request_crystal_overlay_category_refresh("interactions", source="clear_crystal_highlight_contacts")

    def set_crystal_ellipsoid_visible(self, visible: bool) -> None:
            self.crystal_ellipsoid_visible = bool(visible)
            if getattr(self, "crystal_figure_presentation", None) is not None:
                self.refresh_scene(reset_camera=False)
                return
            atom_actor = getattr(self, "atom_actor", None)
            atom_outline_actor = getattr(self, "atom_outline_actor", None)
            molecule = getattr(self, "molecule", None)
            replace_spheres = bool(visible and bool(getattr(molecule, "metadata", {}).get("crystal_view")))
            if atom_actor is not None:
                atom_actor.SetVisibility(not replace_spheres)
            if atom_outline_actor is not None:
                atom_outline_actor.SetVisibility(not replace_spheres and not bool(getattr(self, "_outline_temporarily_hidden", False)))
            ellipsoid_outline = getattr(self, "crystal_ellipsoid_outline_actor", None)
            if ellipsoid_outline is not None and not replace_spheres:
                ellipsoid_outline.SetVisibility(False)
            self._request_crystal_overlay_category_refresh("ellipsoid", source="set_crystal_ellipsoid_visible")

    def set_crystal_ellipsoid_probability(self, probability: int) -> None:
            self.crystal_ellipsoid_probability = int(np.clip(int(probability), 10, 99))
            if getattr(self, "crystal_figure_presentation", None) is not None:
                self.refresh_scene(reset_camera=False)
                return
            if self.crystal_ellipsoid_visible:
                self._request_crystal_overlay_category_refresh("ellipsoid", source="set_crystal_ellipsoid_probability")

    def set_crystal_ellipsoid_style(self, style: str) -> None:
            style = str(style or "solid").strip().lower()
            if style not in {"solid", "wireframe", "translucent", "ortep"}:
                style = "solid"
            self.crystal_ellipsoid_style = style
            if getattr(self, "crystal_figure_presentation", None) is not None:
                self.refresh_scene(reset_camera=False)
                return
            if self.crystal_ellipsoid_visible:
                self._request_crystal_overlay_category_refresh("ellipsoid", source="set_crystal_ellipsoid_style")

    def set_crystal_miller_plane(self, h: int, k: int, l: int) -> None:
            self.crystal_miller_plane = (int(h), int(k), int(l))
            self._request_crystal_overlay_category_refresh("miller_plane", source="set_crystal_miller_plane")

    def clear_crystal_miller_plane(self) -> None:
            self.crystal_miller_plane = None
            self._request_crystal_overlay_category_refresh("miller_plane", source="clear_crystal_miller_plane")

    def set_crystal_void_visible(self, visible: bool, probe_radius: float | None = None, grid: int | None = None, threshold: float | None = None, surface_style: str | None = None) -> None:
            self.crystal_void_visible = bool(visible)
            if probe_radius is not None:
                self.crystal_void_probe_radius = float(probe_radius)
            if grid is not None:
                self.crystal_void_grid = int(grid)
            if threshold is not None:
                self.crystal_void_threshold = float(threshold)
            if surface_style is not None:
                style = str(surface_style or "surface").strip().lower()
                if style in {"surface", "mesh", "points", "transparent"}:
                    self.crystal_void_surface_style = style
            self._request_crystal_overlay_category_refresh("void", source="set_crystal_void_visible")

    def set_crystal_polyhedra_enabled(self, enabled: bool, center_elements: str | None = None, ligand_elements: str | None = None, min_distance: float | None = None, max_distance: float | None = None) -> None:
            self.crystal_polyhedra_enabled = bool(enabled)
            if center_elements is not None:
                self.crystal_polyhedra_center_elements = str(center_elements or "*")
            if ligand_elements is not None:
                self.crystal_polyhedra_ligand_elements = str(ligand_elements or "*")
            if min_distance is not None:
                self.crystal_polyhedra_min_distance = float(min_distance)
            if max_distance is not None:
                self.crystal_polyhedra_max_distance = float(max_distance)
            self._request_crystal_overlay_category_refresh("polyhedra", source="set_crystal_polyhedra_enabled")

    def set_crystal_morphology_visible(self, visible: bool, max_index: int | None = None) -> None:
            self.crystal_morphology_visible = bool(visible)
            if max_index is not None:
                self.crystal_morphology_max_index = int(max(1, min(8, int(max_index))))
            self._request_crystal_overlay_category_refresh("morphology", source="set_crystal_morphology_visible")

    def _build_crystal_cell(self) -> None:
            with perf_span("gui.molecule_view.build_crystal_cell", visible=getattr(self, "crystal_cell_visible", False)):
                return self._build_crystal_cell_impl()

    def _build_crystal_cell_impl(self) -> None:
            if self.molecule is None:
                return
            actor = build_crystal_cell_actor(self.molecule, visible=self.crystal_cell_visible)
            if actor is None:
                return
            self.scene_layers.set_visible(SceneLayer.CRYSTAL_CELL, self.crystal_cell_visible)
            self._add_actor(actor, SceneLayer.CRYSTAL_CELL)
            self.crystal_cell_actor = actor

    def _add_overlay_actor(self, actor: vtk.vtkActor) -> None:
            if actor is None:
                return
            set_actor_non_pickable(actor)
            category = str(getattr(self, "_crystal_overlay_build_category", None) or "interactions")
            if category not in CRYSTAL_OVERLAY_CATEGORIES:
                category = "interactions"
            self._activate_crystal_overlay_category(category, [actor], append=True)

    def _activate_crystal_overlay_category(self, category: str, actors: Sequence[object], *, append: bool = False) -> None:
            if not hasattr(self, "_crystal_overlay_category_actors"):
                self._init_crystal_overlay_cache()
            category = str(category)
            if category not in CRYSTAL_OVERLAY_CATEGORIES:
                return
            current = list(self._crystal_overlay_category_actors.get(category, []) or []) if append else []
            known_ids = {id(actor) for actor in current}
            global_ids = {id(actor) for actor in getattr(self, "crystal_overlay_actors", []) or []}
            for actor in list(actors or []):
                if actor is None:
                    continue
                if getattr(actor, "crystal_transient_highlight", False) and actor not in self._crystal_highlight_actors:
                    self._crystal_highlight_actors.append(actor)
                try:
                    actor.SetVisibility(True)
                except Exception:
                    pass
                if id(actor) not in global_ids:
                    self._add_actor(actor, SceneLayer.INTERACTION)
                    self.crystal_overlay_actors.append(actor)
                    global_ids.add(id(actor))
                if id(actor) not in known_ids:
                    current.append(actor)
                    known_ids.add(id(actor))
            self._crystal_overlay_category_actors[category] = current

    def _remove_crystal_overlay_category(self, category: str) -> None:
            actors = list(getattr(self, "_crystal_overlay_category_actors", {}).get(category, []) or [])
            if not actors:
                return
            remove_ids = {id(actor) for actor in actors}
            self._remove_actors(actors)
            self.crystal_overlay_actors[:] = [actor for actor in self.crystal_overlay_actors if id(actor) not in remove_ids]
            self._crystal_overlay_category_actors[category] = []
            if category == "ellipsoid":
                self.crystal_ellipsoid_outline_actor = None
                self.crystal_ellipsoid_cross_lines_actor = None
            elif category == "interactions":
                self._crystal_highlight_actors = []

    def _set_crystal_overlay_category_visible(self, category: str, visible: bool) -> None:
            for actor in list(getattr(self, "_crystal_overlay_category_actors", {}).get(category, []) or []):
                try:
                    actor.SetVisibility(bool(visible))
                except Exception:
                    pass

    def _crystal_overlay_category_enabled(self, category: str) -> bool:
            if category == "interactions":
                presentation = getattr(self, "crystal_figure_presentation", None)
                return bool(
                    (presentation is not None and presentation.contacts)
                    or self.crystal_hbond_visible
                    or self.crystal_short_contact_visible
                    or self.crystal_halogen_visible
                    or self.crystal_pi_visible
                    or self.crystal_ch_pi_visible
                    or self.crystal_custom_contact_visible
                    or self.crystal_highlight_contact_visible
                )
            if category == "ellipsoid":
                return bool(self.crystal_ellipsoid_visible)
            if category == "miller_plane":
                return self.crystal_miller_plane is not None
            if category == "void":
                return bool(self.crystal_void_visible)
            if category == "polyhedra":
                return bool(self.crystal_polyhedra_enabled and getattr(self, "selected_atoms", None))
            if category == "morphology":
                return bool(self.crystal_morphology_visible)
            return False

    def _crystal_overlay_molecule_key(self) -> tuple[object, ...]:
            mol = getattr(self, "molecule", None)
            if mol is None:
                return (None,)
            metadata = getattr(mol, "metadata", {}) or {}
            atoms = getattr(mol, "atoms", []) or []
            bonds = getattr(mol, "bonds", []) or []
            return (
                id(mol),
                len(atoms),
                len(bonds),
                bool(metadata.get("crystal_view")),
                repr(metadata.get("crystal_unit_cell")),
                repr(metadata.get("crystal_cell_ranges")),
                repr(metadata.get("crystal_figure_state")),
            )

    def _crystal_overlay_cache_key(self, category: str) -> tuple[object, ...]:
            mol_key = self._crystal_overlay_molecule_key()
            if category == "interactions":
                return (
                    category,
                    mol_key,
                    bool(self.crystal_hbond_visible),
                    bool(self.crystal_short_contact_visible),
                    bool(self.crystal_halogen_visible),
                    bool(self.crystal_pi_visible),
                    bool(self.crystal_ch_pi_visible),
                    bool(self.crystal_custom_contact_visible),
                    repr(self.crystal_custom_contacts or getattr(getattr(self, "molecule", None), "metadata", {}).get("crystal_custom_contacts", [])),
                    bool(self.crystal_highlight_contact_visible),
                    repr(self.crystal_highlight_contacts or getattr(getattr(self, "molecule", None), "metadata", {}).get("crystal_highlight_contacts", [])),
                )
            if category == "ellipsoid":
                return (
                    category,
                    mol_key,
                    self.color_mode,
                    self.style_mode,
                    self.crystal_ellipsoid_probability,
                    self.crystal_ellipsoid_style,
                )
            if category == "miller_plane":
                return (category, mol_key, self.crystal_miller_plane)
            if category == "void":
                return (
                    category,
                    mol_key,
                    float(self.crystal_void_probe_radius),
                    int(self.crystal_void_grid),
                    float(self.crystal_void_threshold),
                    str(self.crystal_void_surface_style),
                )
            if category == "polyhedra":
                return (
                    category,
                    mol_key,
                    tuple(int(i) for i in getattr(self, "selected_atoms", []) or []),
                    str(self.crystal_polyhedra_center_elements),
                    str(self.crystal_polyhedra_ligand_elements),
                    float(self.crystal_polyhedra_min_distance),
                    float(self.crystal_polyhedra_max_distance),
                )
            if category == "morphology":
                return (category, mol_key, int(self.crystal_morphology_max_index), round(float(getattr(self, "_scene_radius", 0.0)), 6))
            return (category, mol_key)

    def _make_line_actor(
            self,
            segments: Sequence[tuple[Sequence[float], Sequence[float]]],
            color: tuple[float, float, float],
            *,
            width: float = 2.0,
            dashed: bool = False,
            dash_fraction: float = 0.55,
        ) -> Optional[vtk.vtkActor]:
            return make_line_actor(segments, color, width=width, dashed=dashed, dash_fraction=dash_fraction)

    def _interaction_line_points(self, item: dict) -> Optional[tuple[np.ndarray, np.ndarray]]:
            if self.molecule is None:
                return None
            from molecule_editor.gui.molecule_view_figure import contact_is_visible

            if not contact_is_visible(self, item):
                return None
            if "points" in item:
                try:
                    p0, p1 = item.get("points")
                    return np.asarray(p0, dtype=np.float64), np.asarray(p1, dtype=np.float64)
                except Exception:
                    return None
            if "line" in item:
                try:
                    i, j = item.get("line")
                    if 0 <= int(i) < len(self.molecule.atoms) and 0 <= int(j) < len(self.molecule.atoms):
                        return np.asarray(self.molecule.atoms[int(i)].pos(), dtype=np.float64), np.asarray(self.molecule.atoms[int(j)].pos(), dtype=np.float64)
                except Exception:
                    return None
            return None

    def _build_interaction_overlays(self) -> None:
            if self.molecule is None or not self.molecule.metadata.get("crystal_view"):
                return
            if not self._crystal_overlay_category_enabled("interactions"):
                return
            from molecule_editor.crystal.analysis import analyze_interactions

            presentation = getattr(self, "crystal_figure_presentation", None)
            figure_contacts = None if presentation is None else presentation.contacts
            interactions = list(figure_contacts) if figure_contacts is not None else analyze_interactions(
                self.molecule,
                include_hbonds=self.crystal_hbond_visible,
                include_short_contacts=self.crystal_short_contact_visible,
                include_halogen=self.crystal_halogen_visible,
                include_pi=self.crystal_pi_visible,
                include_ch_pi=self.crystal_ch_pi_visible,
            )
            if self.crystal_custom_contact_visible and figure_contacts is None:
                custom = self.crystal_custom_contacts or self.molecule.metadata.get("crystal_custom_contacts") or []
                interactions.extend([dict(item) for item in custom])
            if self.crystal_highlight_contact_visible:
                highlighted = self.crystal_highlight_contacts or self.molecule.metadata.get("crystal_highlight_contacts") or []
                interactions.extend([dict(item) for item in highlighted])
            from molecule_editor.gui.molecule_view_figure import contact_is_visible

            interactions = [item for item in interactions if contact_is_visible(self, item)]
            self.molecule.metadata["crystal_last_interactions"] = interactions
            by_type: dict[str, list[tuple[Sequence[float], Sequence[float]]]] = {
                "hbond": [],
                "cif_hbond": [],
                "short_contact": [],
                "halogen_bond": [],
                "pi_pi": [],
                "ch_pi": [],
                "custom_contact": [],
                "selected": [],
            }
            for item in interactions:
                pts = self._interaction_line_points(item)
                if pts is None:
                    continue
                kind = str(item.get("type", ""))
                if kind == "hbond" and item.get("source") == "cif_reported":
                    kind = "cif_hbond"
                if kind in by_type:
                    by_type[kind].append(pts)
            specs = [
                ("hbond", (0.52, 0.25, 0.82), 2.0, True),
                ("cif_hbond", (0.10, 0.35, 1.0), 2.2, True),
                ("short_contact", (1.0, 0.25, 0.15), 1.8, True),
                ("halogen_bond", (0.55, 0.10, 0.85), 2.1, True),
                ("pi_pi", (0.10, 0.60, 0.20), 2.4, False),
                ("ch_pi", (0.10, 0.65, 0.65), 1.8, True),
                ("custom_contact", (0.15, 0.15, 0.15), 2.2, True),
                ("selected", (1.0, 0.78, 0.0), 4.0, False),
            ]
            for key, color, width, dashed in specs:
                actor = self._make_line_actor(by_type[key], color, width=width, dashed=dashed)
                if actor is not None:
                    actor.crystal_transient_highlight = key == "selected"
                    self._add_overlay_actor(actor)

    def _build_thermal_ellipsoid_overlays(self) -> None:
            if getattr(self, "crystal_figure_presentation", None) is not None:
                return
            if self.molecule is None or not self.crystal_ellipsoid_visible:
                return
            self.crystal_ellipsoid_outline_actor = None
            actor = build_thermal_ellipsoid_actor(
                self.molecule,
                color_mode=self.color_mode,
                style_mode=getattr(self, "crystal_ellipsoid_style", "solid") if getattr(self, "crystal_ellipsoid_style", "solid") != "solid" else self.style_mode,
                probability=self.crystal_ellipsoid_probability,
            )
            if actor is not None:
                self._add_overlay_actor(actor)
                self.crystal_ellipsoid_cross_lines_actor = None
                if getattr(self, "crystal_ellipsoid_style", "solid") == "ortep":
                    cross_lines_actor = build_thermal_ellipsoid_cross_lines_actor(
                        self.molecule,
                        probability=self.crystal_ellipsoid_probability,
                    )
                    if cross_lines_actor is not None:
                        self.crystal_ellipsoid_cross_lines_actor = cross_lines_actor
                        self._add_overlay_actor(cross_lines_actor)
                policy = getattr(self, "_large_scene_lod_policy", None)
                # Large previews only allow outlines integrated into the surface.
                outline_allowed = self.outline_emphasis_enabled and not (policy is not None and policy.enabled)
                if outline_allowed:
                    outline_actor = build_thermal_ellipsoid_outline_actor(
                        actor,
                        self.renderer.GetActiveCamera(),
                        line_width=2.1 if self.style_mode == "Matte" else 2.4,
                    )
                    if outline_actor is not None:
                        self.crystal_ellipsoid_outline_actor = outline_actor
                        self._add_overlay_actor(outline_actor)

    def _build_miller_plane_overlay(self) -> None:
            if self.molecule is None:
                return
            actor = build_miller_plane_actor(self.molecule, self.crystal_miller_plane)
            if actor is not None:
                self._add_overlay_actor(actor)

    def _build_void_surface_overlay(self) -> None:
            if self.molecule is None or not self.molecule.metadata.get("crystal_view") or not self.crystal_void_visible:
                return
            if len(self.molecule.atoms) == 0 or len(self.molecule.atoms) > 2500:
                return
            cell_md = self.molecule.metadata.get("crystal_unit_cell") or {}
            matrix = np.asarray(cell_md.get("frac_to_cart") or [], dtype=np.float64)
            if matrix.shape != (3, 3):
                return
            ranges = self.molecule.metadata.get("crystal_cell_ranges") or ((0, 1), (0, 1), (0, 1))
            try:
                (a0, a1), (b0, b1), (c0, c1) = ranges
                a0, a1, b0, b1, c0, c1 = float(a0), float(a1), float(b0), float(b1), float(c0), float(c1)
            except Exception:
                a0, a1, b0, b1, c0, c1 = 0.0, 1.0, 0.0, 1.0, 0.0, 1.0
            grid = int(np.clip(self.crystal_void_grid, 12, 42))
            xs = np.linspace(a0, a1, grid)
            ys = np.linspace(b0, b1, grid)
            zs = np.linspace(c0, c1, grid)
            positions = np.asarray([a.pos() for a in self.molecule.atoms], dtype=np.float64)
            from scipy.spatial import cKDTree
            from molecule_editor.crystal.analysis import vdw_radius

            radii = np.asarray([vdw_radius(a.symbol) for a in self.molecule.atoms], dtype=np.float64)
            tree = cKDTree(positions)
            points = vtk.vtkPoints()
            scalars = vtk.vtkFloatArray()
            scalars.SetName("void")
            probe = float(self.crystal_void_probe_radius)
            for z in zs:
                for y in ys:
                    for x in xs:
                        frac = np.array([x, y, z], dtype=np.float64)
                        cart = frac @ matrix
                        dist, idx = tree.query(cart, k=1)
                        val = float(dist - radii[int(idx)] - probe)
                        points.InsertNextPoint(float(cart[0]), float(cart[1]), float(cart[2]))
                        scalars.InsertNextValue(val)
            sg = vtk.vtkStructuredGrid()
            sg.SetDimensions(grid, grid, grid)
            sg.SetPoints(points)
            sg.GetPointData().SetScalars(scalars)
            contour = vtk.vtkContourFilter()
            contour.SetInputData(sg)
            contour.SetValue(0, float(getattr(self, "crystal_void_threshold", 0.0)))
            mapper = vtk.vtkPolyDataMapper()
            mapper.SetInputConnection(contour.GetOutputPort())
            actor = vtk.vtkActor()
            actor.SetMapper(mapper)
            prop = actor.GetProperty()
            prop.SetColor(0.35, 0.65, 1.0)
            style = str(getattr(self, "crystal_void_surface_style", "surface") or "surface").lower()
            prop.SetOpacity(0.38 if style == "transparent" else 0.23)
            if style == "mesh" and hasattr(prop, "SetRepresentationToWireframe"):
                prop.SetRepresentationToWireframe()
            elif style == "points" and hasattr(prop, "SetRepresentationToPoints"):
                prop.SetRepresentationToPoints()
                prop.SetPointSize(2.0)
            prop.SetInterpolationToPhong()
            self._add_overlay_actor(actor)

    def _build_polyhedra_overlay(self) -> None:
            if self.molecule is None or not self.crystal_polyhedra_enabled or not self.selected_atoms:
                return
            from scipy.spatial import ConvexHull
            from molecule_editor.crystal.analysis_suite import PolyhedraSelectionOptions, plan_polyhedra_targets

            pos = np.asarray([a.pos() for a in self.molecule.atoms], dtype=np.float64)
            selected = set(int(i) for i in self.selected_atoms)
            options = PolyhedraSelectionOptions(
                center_elements=str(getattr(self, "crystal_polyhedra_center_elements", "*") or "*"),
                ligand_elements=str(getattr(self, "crystal_polyhedra_ligand_elements", "*") or "*"),
                min_distance=float(getattr(self, "crystal_polyhedra_min_distance", 1.4)),
                max_distance=float(getattr(self, "crystal_polyhedra_max_distance", 3.1)),
            )
            targets = [rec for rec in plan_polyhedra_targets(self.molecule, options) if rec.center_index in selected]
            for record in targets[:8]:
                center_idx = record.center_index
                if not (0 <= int(center_idx) < len(self.molecule.atoms)):
                    continue
                c = pos[int(center_idx)]
                neigh = list(record.ligand_indices)
                if len(neigh) < 4:
                    continue
                pts_np = pos[np.asarray(neigh, dtype=np.int64)]
                try:
                    hull = ConvexHull(pts_np)
                except Exception:
                    continue
                points = vtk.vtkPoints()
                for pnt in pts_np:
                    points.InsertNextPoint(float(pnt[0]), float(pnt[1]), float(pnt[2]))
                polys = vtk.vtkCellArray()
                for tri in hull.simplices:
                    cell = vtk.vtkTriangle()
                    for k in range(3):
                        cell.GetPointIds().SetId(k, int(tri[k]))
                    polys.InsertNextCell(cell)
                poly = vtk.vtkPolyData()
                poly.SetPoints(points)
                poly.SetPolys(polys)
                mapper = vtk.vtkPolyDataMapper()
                mapper.SetInputData(poly)
                actor = vtk.vtkActor()
                actor.SetMapper(mapper)
                prop = actor.GetProperty()
                prop.SetColor(0.8, 0.55, 0.20)
                prop.SetOpacity(0.32)
                prop.SetInterpolationToFlat()
                self._add_overlay_actor(actor)

    def _build_bfdh_morphology_overlay(self) -> None:
            if self.molecule is None or not self.molecule.metadata.get("crystal_view") or not self.crystal_morphology_visible:
                return
            from scipy.spatial import ConvexHull

            cell_md = self.molecule.metadata.get("crystal_unit_cell") or {}
            matrix = np.asarray(cell_md.get("frac_to_cart") or [], dtype=np.float64)
            if matrix.shape != (3, 3):
                return
            try:
                rec = np.linalg.inv(matrix).T
            except Exception:
                return
            positions = np.asarray([a.pos() for a in self.molecule.atoms], dtype=np.float64)
            center = positions.mean(axis=0) if len(positions) else np.zeros(3)
            normals: list[np.ndarray] = []
            distances: list[float] = []
            hkls: list[tuple[int, int, int]] = []
            # Low-index faces.  Distance is proportional to d_hkl, giving a compact
            # BFDH-like morphology useful as a first visual approximation.
            max_index = int(max(1, min(8, int(getattr(self, "crystal_morphology_max_index", 3)))))
            for h in range(0, max_index + 1):
                for k in range(0, max_index + 1):
                    for l in range(0, max_index + 1):
                        if h == k == l == 0:
                            continue
                        g = h * rec[0] + k * rec[1] + l * rec[2]
                        gnorm = float(np.linalg.norm(g))
                        if gnorm < 1.0e-10:
                            continue
                        n = g / gnorm
                        d = 1.0 / gnorm
                        normals.append(n)
                        distances.append(d)
                        hkls.append((h, k, l))
            if not normals:
                return
            max_d = max(distances) or 1.0
            scale = max(self._scene_radius * 0.85, 2.0)
            planes: list[tuple[np.ndarray, float]] = []
            for n, d in zip(normals, distances):
                # BFDH face central distance approximately follows d_hkl.
                rho = scale * (0.35 + 0.65 * d / max_d)
                planes.append((n, rho))
                planes.append((-n, rho))
            verts: list[np.ndarray] = []
            for (n1, d1), (n2, d2), (n3, d3) in combinations(planes, 3):
                a = np.vstack([n1, n2, n3])
                det = float(np.linalg.det(a))
                if abs(det) < 1.0e-8:
                    continue
                try:
                    x = np.linalg.solve(a, np.array([d1, d2, d3], dtype=np.float64))
                except Exception:
                    continue
                if all(float(np.dot(n, x)) <= d + 1.0e-6 for n, d in planes):
                    p = x + center
                    if not any(np.linalg.norm(p - q) < 1.0e-5 for q in verts):
                        verts.append(p)
            if len(verts) < 4:
                return
            pts_np = np.asarray(verts, dtype=np.float64)
            try:
                hull = ConvexHull(pts_np)
            except Exception:
                return
            points = vtk.vtkPoints()
            for pnt in pts_np:
                points.InsertNextPoint(float(pnt[0]), float(pnt[1]), float(pnt[2]))
            polys = vtk.vtkCellArray()
            for tri in hull.simplices:
                cell = vtk.vtkTriangle()
                for k in range(3):
                    cell.GetPointIds().SetId(k, int(tri[k]))
                polys.InsertNextCell(cell)
            poly = vtk.vtkPolyData()
            poly.SetPoints(points)
            poly.SetPolys(polys)
            mapper = vtk.vtkPolyDataMapper()
            mapper.SetInputData(poly)
            actor = vtk.vtkActor()
            actor.SetMapper(mapper)
            prop = actor.GetProperty()
            prop.SetColor(0.75, 0.82, 1.0)
            prop.SetOpacity(0.18)
            prop.SetInterpolationToFlat()
            self._add_overlay_actor(actor)

    def _build_crystal_overlays(self) -> None:
            with perf_span("gui.molecule_view.build_crystal_overlays", atom_count=len(getattr(getattr(self, "molecule", None), "atoms", []) or [])):
                return self._build_crystal_overlays_impl()

    def _build_crystal_overlays_impl(self) -> None:
            self._refresh_crystal_overlay_categories(CRYSTAL_OVERLAY_CATEGORIES)

    def _build_crystal_overlay_category(self, category: str) -> None:
            if category == "interactions":
                self._build_interaction_overlays()
            elif category == "ellipsoid":
                self._build_thermal_ellipsoid_overlays()
            elif category == "miller_plane":
                self._build_miller_plane_overlay()
            elif category == "void":
                self._build_void_surface_overlay()
            elif category == "polyhedra":
                self._build_polyhedra_overlay()
            elif category == "morphology":
                self._build_bfdh_morphology_overlay()

    def _refresh_crystal_overlay_category(self, category: str) -> None:
            if category not in CRYSTAL_OVERLAY_CATEGORIES:
                return
            if not self._crystal_overlay_category_enabled(category):
                # Remove disabled props from the renderer. Keeping hidden cached
                # actors attached can leave stale crystal overlays in captures or
                # after rapid view updates; cached instances are reattached on enable.
                self._remove_crystal_overlay_category(category)
                return
            key = self._crystal_overlay_cache_key(category)
            cached = getattr(self, "_crystal_overlay_actor_cache", {}).get(category)
            if cached is not None and cached[0] == key:
                perf_event("gui.molecule_view.crystal_overlay_category_cache_hit", category=category)
                self._activate_crystal_overlay_category(category, cached[1])
                if category == "ellipsoid":
                    self.crystal_ellipsoid_outline_actor = next(
                        (
                            actor
                            for actor in cached[1]
                            if actor.GetMapper().GetInputConnection(0, 0).GetProducer().GetClassName()
                            == "vtkPolyDataSilhouette"
                        ),
                        None,
                    )
                    self.crystal_ellipsoid_cross_lines_actor = next(
                        (
                            actor
                            for actor in cached[1]
                            if actor.GetMapper().GetInputConnection(0, 0) is not None
                            and actor.GetMapper().GetInputConnection(0, 0).GetProducer().GetClassName() == "vtkTrivialProducer"
                            and actor.GetMapper().GetInput().GetNumberOfLines() > 0
                        ),
                        None,
                    )
                return
            perf_event("gui.molecule_view.crystal_overlay_category_cache_miss", category=category)
            self._remove_crystal_overlay_category(category)
            previous_category = getattr(self, "_crystal_overlay_build_category", None)
            self._crystal_overlay_build_category = category
            self._crystal_overlay_category_actors[category] = []
            try:
                with perf_span("gui.molecule_view.build_crystal_overlay_category", category=category):
                    self._build_crystal_overlay_category(category)
            finally:
                self._crystal_overlay_build_category = previous_category
            actors = list(self._crystal_overlay_category_actors.get(category, []) or [])
            self._crystal_overlay_actor_cache[category] = (key, actors)

    def _refresh_crystal_overlay_categories(self, categories: object | None = None) -> None:
            if not hasattr(self, "_crystal_overlay_actor_cache"):
                self._init_crystal_overlay_cache()
            for category in CRYSTAL_OVERLAY_CATEGORIES:
                if category in self._normalize_crystal_overlay_categories(categories):
                    self._refresh_crystal_overlay_category(category)
