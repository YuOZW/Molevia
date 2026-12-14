from __future__ import annotations

from functools import lru_cache
import os
from typing import Any, Optional

from PySide6 import QtCore, QtGui

from molecule_editor.config.constants import (
    EXPORT_GLYPH_PHI_RESOLUTION,
    EXPORT_GLYPH_THETA_RESOLUTION,
    LABEL_FONT_SCALE,
    LABEL_MIN_FONT_SIZE,
    LABEL_MAX_FONT_SIZE,
    LABEL_OCCLUSION_EPSILON,
)
from molecule_editor.core.arrays import molecule_positions
from molecule_editor.core.performance import perf_span
from molecule_editor.crystal.figure_state import is_crystal_label_mode
from molecule_editor.rendering.layers import SceneLayer
from molecule_editor.rendering.quality import apply_rendering_quality_preset, restore_rendering_quality_state
from molecule_editor.utils.geometry import clamp, unit_vector
from molecule_editor.utils.lazy_numpy import np
from molecule_editor.utils.lazy_vtk import vtk


@lru_cache(maxsize=1)
def _rendering_labels_module() -> Any:
    from molecule_editor.rendering import labels

    return labels


@lru_cache(maxsize=1)
def _rendering_styles_module() -> Any:
    from molecule_editor.rendering import styles

    return styles


@lru_cache(maxsize=1)
def _numpy_support_module() -> Any:
    from vtkmodules.util import numpy_support

    return numpy_support


def _make_label_items(*args: Any, **kwargs: Any) -> list[Any]:
    return _rendering_labels_module().make_label_items(*args, **kwargs)


def _atom_radius(symbol: str, display_mode: str) -> float:
    return float(_rendering_styles_module().atom_radius(symbol, display_mode))


def _vtk_to_numpy(*args: Any, **kwargs: Any) -> Any:
    return _numpy_support_module().vtk_to_numpy(*args, **kwargs)


class LabelExportMixin:
    def _build_labels(self) -> None:
            with perf_span("gui.molecule_view.build_labels", atom_label_mode=getattr(self, "atom_label_mode", ""), atom_count=len(getattr(getattr(self, "molecule", None), "atoms", []) or [])):
                return self._build_labels_impl()

    def _build_labels_impl(self) -> None:
            if self.molecule is None:
                return
            state = self.molecule.metadata.get("crystal_figure_state") or {}
            presentation = getattr(self, "crystal_figure_presentation", None)
            self._build_crystal_measurement_annotations(state, presentation)
            policy = getattr(self, "_large_scene_lod_policy", None)
            figure_mode = state.get("label_mode")
            if is_crystal_label_mode(figure_mode) and presentation is not None:
                from molecule_editor.crystal.figure_state import crystal_label_texts, display_instance_ids

                texts = crystal_label_texts(self.molecule, state, presentation.visible, presentation.contacts)
                self.label_items = _make_label_items(self.molecule, self.atom_label_mode, text_by_index=texts)
                self._crystal_label_ids = display_instance_ids(self.molecule)
                self._unplaced_crystal_labels = set(texts) - {item.index for item in self.label_items}
            elif policy is not None and policy.enabled and not policy.build_labels:
                self.label_items = []
                return
            elif figure_mode == "none":
                self.label_items = []
            else:
                visible = None if presentation is None else sorted(presentation.visible)
                self.label_items = _make_label_items(self.molecule, self.atom_label_mode, indices=visible)
            color = state.get("label_color")
            if isinstance(color, (tuple, list)) and len(color) == 3 and all(type(part) is int and 0 <= part <= 255 for part in color):
                rgb = tuple(part / 255 for part in color)
                for item in self.label_items:
                    item.mapper.GetTextProperty().SetColor(*rgb)
            for item in self.label_items:
                self._add_actor2d(item.actor, layer=SceneLayer.LABEL)
            self._update_label_positions()

    def refresh_labels(self) -> None:
            label_items = getattr(self, "label_items", []) or []
            atom_label_mode = getattr(self, "atom_label_mode", "none")
            with perf_span(
                "gui.molecule_view.refresh_labels",
                label_count=len(label_items),
                atom_label_mode=atom_label_mode,
            ):
                return self._refresh_labels_impl()

    def _refresh_labels_impl(self) -> None:
            label_items = getattr(self, "label_items", None)
            if label_items is None:
                self.label_items = []
                label_items = self.label_items
            has_existing_labels = bool(label_items)
            if getattr(self, "atom_label_mode", "none") == "none" and not has_existing_labels:
                return
            self._remove_actors([item.actor for item in label_items])
            label_items.clear()
            self._build_labels()
            # compatibility guard text for tests: if has_existing_labels or self.label_items:
            if (has_existing_labels or self.label_items):
                if not getattr(self, "_suppress_dirty_label_render", False):
                    self._render()

    def _world_to_display(self, p: np.ndarray) -> tuple[float, float, float]:
            self.renderer.SetWorldPoint(float(p[0]), float(p[1]), float(p[2]), 1.0)
            self.renderer.WorldToDisplay()
            x, y, z = self.renderer.GetDisplayPoint()
            return float(x), float(y), float(z)

    def _camera_right_vector(self) -> np.ndarray:
            camera = self.renderer.GetActiveCamera()
            direction = np.asarray(camera.GetDirectionOfProjection(), dtype=np.float64)
            up = np.asarray(camera.GetViewUp(), dtype=np.float64)
            right = np.cross(direction, up)
            norm = float(np.linalg.norm(right))
            if norm < 1.0e-12:
                return np.array([1.0, 0.0, 0.0], dtype=np.float64)
            return right / norm

    def _label_occluded_by_front_atom(
            self,
            label_index: int,
            label_xy: np.ndarray,
            tree: cKDTree,
            screen_xy: np.ndarray,
            screen_radii: np.ndarray,
            positions: np.ndarray,
            radii: np.ndarray,
            max_screen_radius: float,
        ) -> bool:
            """Return True when another atom is in front of the labeled atom.

            The label itself is 2D, so it does not participate in the depth buffer.
            We therefore do a CPU-side visibility test:
            1. Find screen-near atoms with a KD-tree.
            2. For those candidates, do ray-sphere intersection in world space.
            3. Hide the label when another sphere intersects the same screen ray
               before the target atom's visible front surface.
            """
            if not (0 <= label_index < positions.shape[0]):
                return True

            # Screen-space candidate search.  Query with the maximum screen radius,
            # then filter by each candidate's actual projected radius.
            candidate_ids = tree.query_ball_point(label_xy, max_screen_radius)
            if not candidate_ids:
                return False
            candidate_ids = np.asarray(candidate_ids, dtype=np.int64)
            candidate_ids = candidate_ids[candidate_ids != int(label_index)]
            if candidate_ids.size == 0:
                return False

            delta_xy = screen_xy[candidate_ids] - label_xy[None, :]
            close = np.einsum("ij,ij->i", delta_xy, delta_xy) <= (screen_radii[candidate_ids] + 1.0) ** 2
            candidate_ids = candidate_ids[close]
            if candidate_ids.size == 0:
                return False

            ray_origin, ray_direction = self._ray_for_display_position(float(label_xy[0]), float(label_xy[1]))
            if float(np.linalg.norm(ray_direction)) < 1.0e-12:
                return False

            target_center = positions[label_index]
            rel_target = target_center - ray_origin
            target_t_center = float(np.dot(rel_target, ray_direction))
            target_d2 = float(np.dot(rel_target, rel_target) - target_t_center * target_t_center)
            target_disc = float(radii[label_index] * radii[label_index] - target_d2)
            if target_disc < 0.0:
                # Numerical fallback.  The projected label point should pass through
                # the center, so this should rarely happen.
                target_front = target_t_center
            else:
                target_half = float(np.sqrt(max(target_disc, 0.0)))
                t0 = target_t_center - target_half
                t1 = target_t_center + target_half
                target_front = t0 if t0 > 0.0 else t1

            if target_front <= 0.0:
                return True

            centers = positions[candidate_ids]
            rr = radii[candidate_ids]
            rel = centers - ray_origin[None, :]
            t_center = rel @ ray_direction
            rel2 = np.einsum("ij,ij->i", rel, rel)
            d2 = rel2 - t_center * t_center
            disc = rr * rr - d2
            hits = disc >= 0.0
            if not np.any(hits):
                return False

            half = np.zeros_like(t_center)
            half[hits] = np.sqrt(np.maximum(disc[hits], 0.0))
            t0 = t_center - half
            t1 = t_center + half
            front = np.where(t0 > 0.0, t0, t1)
            front_hits = hits & (front > 0.0) & (front < target_front - LABEL_OCCLUSION_EPSILON)
            return bool(np.any(front_hits))

    def _ray_for_display_position(self, x: float, y: float) -> tuple[np.ndarray, np.ndarray]:
            p_near = self._display_to_world(int(round(x)), int(round(y)), 0.0)
            p_far = self._display_to_world(int(round(x)), int(round(y)), 1.0)
            camera = self.renderer.GetActiveCamera()
            if camera.GetParallelProjection():
                ray_origin = p_near
                ray_direction = unit_vector(p_far - p_near)
            else:
                ray_origin = np.asarray(camera.GetPosition(), dtype=np.float64)
                ray_direction = unit_vector(p_near - ray_origin)
                if float(np.linalg.norm(ray_direction)) < 1e-12:
                    ray_direction = unit_vector(p_far - p_near)
            return ray_origin, ray_direction

    def _camera_composite_matrix(self) -> np.ndarray:
            camera = self.renderer.GetActiveCamera()
            aspect = float(self.renderer.GetTiledAspectRatio())
            vtk_matrix = camera.GetCompositeProjectionTransformMatrix(aspect, -1.0, 1.0)
            matrix = np.empty((4, 4), dtype=np.float64)
            for r in range(4):
                for c in range(4):
                    matrix[r, c] = float(vtk_matrix.GetElement(r, c))
            return matrix

    def _project_points_to_display(self, positions: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            """Project world points to display coordinates using the current camera.

            This vectorized path avoids calling renderer.WorldToDisplay for every
            atom and keeps the 50k-atom scene responsive when labels are enabled.
            """
            w, h = self.render_window.GetSize()
            if positions.size == 0:
                return np.empty((0, 2), dtype=np.float64), np.empty((0,), dtype=np.float64)

            matrix = self._camera_composite_matrix()
            ones = np.ones((positions.shape[0], 1), dtype=np.float64)
            homo = np.concatenate([positions, ones], axis=1)
            clip = homo @ matrix.T
            denom = clip[:, 3]
            valid = np.abs(denom) > 1.0e-12

            ndc = np.full((positions.shape[0], 3), np.nan, dtype=np.float64)
            ndc[valid] = clip[valid, :3] / denom[valid, None]

            screen_xy = np.empty((positions.shape[0], 2), dtype=np.float64)
            screen_xy[:, 0] = (ndc[:, 0] + 1.0) * 0.5 * float(w)
            screen_xy[:, 1] = (ndc[:, 1] + 1.0) * 0.5 * float(h)
            return screen_xy, ndc[:, 2]

    def _screen_radii_for_atoms(self, positions: np.ndarray, radii: np.ndarray) -> np.ndarray:
            right = self._camera_right_vector()
            edge_positions = positions + right[None, :] * radii[:, None]
            center_xy, _ = self._project_points_to_display(positions)
            edge_xy, _ = self._project_points_to_display(edge_positions)
            screen_radii = np.linalg.norm(edge_xy - center_xy, axis=1)
            return np.nan_to_num(screen_radii, nan=0.0, posinf=0.0, neginf=0.0)

    def _sync_labels_before_render(self, caller=None, event=None) -> None:  # noqa: ANN001
            if self._vtk_is_shutting_down:
                return
            if self._syncing_labels_before_render:
                return
            if self._suppress_labels_for_export:
                for item in self.label_items:
                    item.actor.SetVisibility(False)
                return
            self._syncing_labels_before_render = True
            try:
                self._update_label_positions()
            finally:
                self._syncing_labels_before_render = False

    def _update_label_positions(self) -> None:
            self._update_crystal_measurement_labels()
            if self.molecule is None or not self.label_items:
                return
            state = self.molecule.metadata.get("crystal_figure_state") or {}
            if is_crystal_label_mode(state.get("label_mode")):
                self._position_crystal_figure_labels(state)
                return
            if len(self.molecule.atoms) > 1000:
                for item in self.label_items:
                    item.actor.SetVisibility(False)
                return

            positions = molecule_positions(self.molecule, dtype=np.float64)
            radii = np.asarray([_atom_radius(a.symbol, self.display_mode) for a in self.molecule.atoms], dtype=np.float64)
            screen_xy, ndc_z = self._project_points_to_display(positions)
            screen_radii = self._screen_radii_for_atoms(positions, radii)
            # Label size follows the apparent atom size caused by zoom/depth, but
            # does not differ by element.  Use one representative radius for all atoms.
            representative_radius = float(np.nanmedian(radii)) if radii.size else 1.0
            label_screen_radii = self._screen_radii_for_atoms(positions, np.full_like(radii, representative_radius))
            w, h = self.render_window.GetSize()

            finite = np.isfinite(screen_xy).all(axis=1) & np.isfinite(ndc_z)
            onscreen = (
                finite
                & (screen_xy[:, 0] >= -200.0)
                & (screen_xy[:, 0] <= float(w) + 200.0)
                & (screen_xy[:, 1] >= -200.0)
                & (screen_xy[:, 1] <= float(h) + 200.0)
                & (ndc_z >= -1.0)
                & (ndc_z <= 1.0)
            )

            if positions.shape[0] == 0:
                return

            # KD-tree is built from all finite atom centers.  Screen-space candidates
            # are then validated with exact ray-sphere intersections.
            from scipy.spatial import cKDTree

            finite_ids = np.flatnonzero(finite)
            if finite_ids.size == 0:
                for item in self.label_items:
                    item.actor.SetVisibility(False)
                return
            tree = cKDTree(screen_xy[finite_ids])
            max_screen_radius = float(max(1.0, np.nanmax(screen_radii[finite_ids]) + 2.0))

            for item in self.label_items:
                idx = int(item.index)
                if not (0 <= idx < len(self.molecule.atoms)) or not bool(onscreen[idx]):
                    item.actor.SetVisibility(False)
                    continue

                label_xy = screen_xy[idx]
                local_tree = tree
                # cKDTree indices refer to finite_ids, so wrap the occlusion test by
                # mapping candidate ids back to atom ids.
                candidate_local = local_tree.query_ball_point(label_xy, max_screen_radius)
                if candidate_local:
                    candidate_ids = finite_ids[np.asarray(candidate_local, dtype=np.int64)]
                    delta_xy = screen_xy[candidate_ids] - label_xy[None, :]
                    close = np.einsum("ij,ij->i", delta_xy, delta_xy) <= (screen_radii[candidate_ids] + 1.0) ** 2
                    candidate_ids = candidate_ids[close]
                else:
                    candidate_ids = np.empty((0,), dtype=np.int64)

                occluded = False
                if candidate_ids.size > 0:
                    # Inline exact ray-sphere test using the filtered candidates.
                    candidate_ids = candidate_ids[candidate_ids != idx]
                    if candidate_ids.size > 0:
                        ray_origin, ray_direction = self._ray_for_display_position(float(label_xy[0]), float(label_xy[1]))
                        rel_target = positions[idx] - ray_origin
                        target_t_center = float(np.dot(rel_target, ray_direction))
                        target_d2 = float(np.dot(rel_target, rel_target) - target_t_center * target_t_center)
                        target_disc = float(radii[idx] * radii[idx] - target_d2)
                        if target_disc >= 0.0:
                            target_half = float(np.sqrt(max(target_disc, 0.0)))
                            target_front = target_t_center - target_half
                            if target_front <= 0.0:
                                target_front = target_t_center + target_half
                        else:
                            target_front = target_t_center

                        rel = positions[candidate_ids] - ray_origin[None, :]
                        t_center = rel @ ray_direction
                        rel2 = np.einsum("ij,ij->i", rel, rel)
                        d2 = rel2 - t_center * t_center
                        rr = radii[candidate_ids]
                        disc = rr * rr - d2
                        hits = disc >= 0.0
                        if np.any(hits):
                            half = np.zeros_like(t_center)
                            half[hits] = np.sqrt(np.maximum(disc[hits], 0.0))
                            t0 = t_center - half
                            t1 = t_center + half
                            front = np.where(t0 > 0.0, t0, t1)
                            occluded = bool(np.any(hits & (front > 0.0) & (front < target_front - LABEL_OCCLUSION_EPSILON)))

                if occluded:
                    item.actor.SetVisibility(False)
                    continue

                pixel_radius = max(1.0, float(label_screen_radii[idx]))
                font_size = int(max(1, round(clamp(pixel_radius * LABEL_FONT_SCALE, LABEL_MIN_FONT_SIZE, LABEL_MAX_FONT_SIZE))))
                item.mapper.GetTextProperty().SetFontSize(font_size)
                item.actor.SetPosition(float(label_xy[0]), float(label_xy[1]))
                item.actor.SetVisibility(True)

    def _position_crystal_figure_labels(self, state: dict) -> None:
        width, height = self.render_window.GetSize()
        if width <= 0 or height <= 0:
            return
        positions = molecule_positions(self.molecule, dtype=np.float64)
        xy, z = self._project_points_to_display(positions)
        fixed = state.get("label_offsets") or {}
        preview = getattr(self, "_crystal_label_drag", None)
        if preview and preview.get("offset") is not None:
            fixed = {**fixed, preview["id"]: preview["offset"]}
        ids = self._crystal_label_ids
        boxes = []
        unplaced = set(self._unplaced_crystal_labels)
        font_size = max(8, min(48, int(state.get("label_size", 14))))
        for item in sorted(self.label_items, key=lambda item: (ids[item.index] not in fixed, item.index)):
            x, y = xy[item.index]
            label_id = ids[item.index]
            item.actor.SetVisibility(False)
            if not np.isfinite([x, y, z[item.index]]).all() or not -1 <= z[item.index] <= 1:
                unplaced.add(item.index)
                continue
            half_w = max(font_size, len(item.mapper.GetInput()) * font_size * 0.34)
            half_h = font_size * 0.75
            offset = fixed.get(label_id)
            offsets = [(offset[0] * width, offset[1] * height)] if offset is not None else [
                (half_w + 10, font_size + 10), (-half_w - 10, font_size + 10),
                (0, -font_size - 10), (half_w + 10, -font_size - 10), (0, font_size * 3),
            ]
            for dx, dy in offsets:
                px, py = x + dx, y + dy
                box = (px - half_w, py - half_h, px + half_w, py + half_h)
                if not (0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height):
                    continue
                if offset is None and any(box[0] < right and box[2] > left and box[1] < top and box[3] > bottom for left, bottom, right, top in boxes):
                    continue
                boxes.append(box)
                item.mapper.GetTextProperty().SetFontSize(font_size)
                item.actor.SetPosition(float(px), float(py))
                item.actor.SetVisibility(True)
                break
            else:
                unplaced.add(item.index)
        self.molecule.metadata["crystal_unplaced_label_ids"] = [ids[index] for index in sorted(unplaced) if ids[index] is not None]

    def _handle_crystal_label_mouse_event(self, event) -> bool:
        state = (getattr(getattr(self, "molecule", None), "metadata", {}) or {}).get("crystal_figure_state") or {}
        if not is_crystal_label_mode(state.get("label_mode")) or not self.label_items:
            return False
        kind = event.type()
        mouse = QtCore.QEvent.Type
        if kind not in (mouse.MouseButtonPress, mouse.MouseMove, mouse.MouseButtonRelease):
            return False
        width, height = self.render_window.GetSize()
        if width <= 0 or height <= 0:
            return False
        point = event.position()
        x = point.x() * width / max(1, self.vtk_widget.width())
        y = height - point.y() * height / max(1, self.vtk_widget.height())
        drag = getattr(self, "_crystal_label_drag", None)
        if drag is None:
            if kind != mouse.MouseButtonPress or event.button() != QtCore.Qt.LeftButton or not event.modifiers() & QtCore.Qt.AltModifier:
                return False
            hits = []
            for item in self.label_items:
                if not item.actor.GetVisibility():
                    continue
                px, py = item.actor.GetPosition()
                font = item.mapper.GetTextProperty().GetFontSize()
                if abs(x - px) <= max(font, len(item.mapper.GetInput()) * font * 0.35) and abs(y - py) <= font:
                    hits.append(((x - px) ** 2 + (y - py) ** 2, item.index, px - x, py - y))
            if not hits:
                return False
            _, index, grab_x, grab_y = min(hits)
            self._crystal_label_drag = {"id": self._crystal_label_ids[index], "index": index, "grab": (grab_x, grab_y)}
            return True
        if kind not in (mouse.MouseMove, mouse.MouseButtonRelease):
            return True
        ax, ay, _ = self._world_to_display(np.asarray(self.molecule.atoms[drag["index"]].pos()))
        shift = [(x + drag["grab"][0] - ax) / width, (y + drag["grab"][1] - ay) / height]
        drag["offset"] = shift
        if kind == mouse.MouseButtonRelease:
            self._crystal_label_drag = None
            callback = getattr(self.window(), "_commit_crystal_label_position", None)
            if callable(callback) and drag["id"] is not None:
                callback(drag["id"], shift)
        else:
            self._position_crystal_figure_labels(state)
            self._render()
        return True

    def _clear_crystal_measurement_annotations(self) -> None:
        self._remove_actors(getattr(self, "_crystal_measurement_actors", []))
        self._crystal_measurement_actors = []
        self._crystal_measurement_labels = []
        self._crystal_legend_labels = []

    def _build_crystal_measurement_annotations(self, state: dict, presentation) -> None:
        self._clear_crystal_measurement_annotations()
        if presentation is None:
            return
        from molecule_editor.crystal.figure_state import display_instance_ids
        from molecule_editor.rendering.crystal_overlay_actors import make_line_actor

        by_id = {ident: index for index, ident in enumerate(display_instance_ids(self.molecule)) if ident is not None}
        color = (0.14, 0.23, 0.50)
        segments = []
        for measurement in state.get("measurements", ()):
            indices = [by_id.get(ident) for ident in measurement.get("instances", [])]
            if len(indices) not in (2, 3, 4) or not all(index in presentation.visible for index in indices):
                continue
            positions = [self.molecule.atoms[index].pos() for index in indices]
            segments.extend(zip(positions[:-1], positions[1:]))
            point = tuple(float(value) for value in np.mean(positions, axis=0))
            self._add_crystal_figure_text(str(measurement.get("text", "")), color, point)
        line_actor = make_line_actor(segments, color, width=1.3, dashed=True)
        if line_actor is not None:
            self._crystal_measurement_actors.append(line_actor)
            self._add_actor(line_actor, SceneLayer.MEASUREMENT)
        if state.get("geometry_annotations"):
            from molecule_editor.crystal.figure_geometry import evaluate_geometry_annotation
            from molecule_editor.rendering.crystal_geometry_annotations import geometry_annotation_segments, geometry_plane_actor

            for row, record in enumerate(state["geometry_annotations"]):
                evaluated = evaluate_geometry_annotation(self.molecule, record)
                state["geometry_annotations"][row] = evaluated
                groups = evaluated.get("resolved_indices") or []
                if evaluated["status"] == "unresolved" or any(index not in presentation.visible for group in groups for index in group):
                    continue
                for plane, group in zip(evaluated.get("planes", ()), groups):
                    actor = geometry_plane_actor(plane, [self.molecule.atoms[index].pos() for index in group]) if record.get("kind") != "centroid" else None
                    if actor is not None:
                        self._crystal_measurement_actors.append(actor)
                        self._add_actor(actor, SceneLayer.MEASUREMENT)
                actor = make_line_actor(geometry_annotation_segments(evaluated), color, width=1.5, dashed=True)
                if actor is not None:
                    self._crystal_measurement_actors.append(actor)
                    self._add_actor(actor, SceneLayer.MEASUREMENT)
                points = evaluated.get("points") or []
                if points:
                    self._add_crystal_figure_text(evaluated.get("name") or evaluated["kind"], color, tuple(np.mean(points, axis=0)))
                    self._add_crystal_figure_text(evaluated["text"], color)
        if state.get("show_crystal_axes"):
            cell = self.molecule.metadata.get("crystal_unit_cell") or {}
            matrix = np.asarray(cell.get("frac_to_cart") or [])
            if matrix.shape == (3, 3):
                self._add_crystal_figure_text("0", (0.1, 0.1, 0.1), (0.0, 0.0, 0.0))
                for name, vector, axis_color in zip("abc", matrix, ((0.72, 0.17, 0.18), (0.08, 0.48, 0.20), (0.09, 0.26, 0.72))):
                    endpoint = tuple(float(value) for value in vector * 0.33)
                    axis_actor = make_line_actor([((0.0, 0.0, 0.0), endpoint)], axis_color, width=2.2)
                    if axis_actor is not None:
                        self._crystal_measurement_actors.append(axis_actor)
                        self._add_actor(axis_actor, SceneLayer.MEASUREMENT)
                    self._add_crystal_figure_text(name, axis_color, endpoint)
        for text, rgb in self._crystal_contact_legend(presentation.contacts or ()):
            self._add_crystal_figure_text(text, rgb)

    def _add_crystal_figure_text(self, text: str, color, point=None) -> None:
        label = _rendering_labels_module().make_text_label(-1, text)
        label.mapper.GetTextProperty().SetColor(*color)
        if point is not None:
            self._crystal_measurement_labels.append((label, point))
        else:
            label.mapper.GetTextProperty().SetJustificationToLeft()
            self._crystal_legend_labels.append(label)
        self._crystal_measurement_actors.append(label.actor)
        self._add_actor2d(label.actor, layer=SceneLayer.MEASUREMENT)

    @staticmethod
    def _crystal_contact_legend(contacts) -> list:
        groups = {(row.get("type"), row.get("source")) for row in contacts}
        definitions = (
            ("hbond", "cif_reported", "-- CIF-reported H bonds", (0.10, 0.35, 1.0)),
            ("hbond", "geometry_candidate", "-- H-bond / D···A candidates", (0.52, 0.25, 0.82)),
            ("short_contact", "geometry_candidate", "-- Intermolecular short contacts", (1.0, 0.25, 0.15)),
            ("halogen_bond", "geometry_candidate", "-- Halogen contact candidates", (0.15, 0.60, 0.75)),
            ("pi_pi", "geometry_candidate", "-- π contact candidates", (0.80, 0.40, 0.12)),
        )
        return [(text, color) for kind, source, text, color in definitions if (kind, source) in groups]

    def _update_crystal_measurement_labels(self) -> None:
        origin = None
        for label, point in getattr(self, "_crystal_measurement_labels", []):
            x, y, _ = self._world_to_display(point)
            name = label.mapper.GetInput()
            if name == "0":
                origin = (x, y)
            elif name in ("a", "b", "c") and origin is not None and np.hypot(x - origin[0], y - origin[1]) < 16:
                x, y = origin[0] + 20, origin[1] - 14
            label.actor.SetPosition(float(x), float(y + 14))
        for row, label in enumerate(getattr(self, "_crystal_legend_labels", [])):
            label.actor.SetPosition(12, 14 + 18 * row)

    def _render(self) -> None:
            with perf_span("gui.molecule_view.render"):
                return self._render_impl()

    def _render_impl(self) -> None:
            if self._vtk_is_shutting_down:
                return
            if os.environ.get("MOLEVIA_DISABLE_VTK_RENDER") == "1":
                return
            if os.environ.get("QT_QPA_PLATFORM", "").strip().lower().startswith("offscreen"):
                return
            try:
                self.render_window.Render()
            except Exception:
                # During application shutdown, native OpenGL handles can already be
                # invalidated by Qt/Windows.  Rendering is optional at that point,
                # so avoid propagating shutdown-only errors.
                return

    def _set_export_atom_quality(self) -> tuple[bool, Optional[tuple[int, int]], bool, bool]:
            """Use extra-fine glyph spheres while exporting still images."""
            old_high_quality = self._atom_glyph_high_quality
            old_resolution: Optional[tuple[int, int]] = None
            old_axes_widget = bool(self.axes_visible)
            old_axis_labels = bool(self.axes.GetAxisLabels()) if hasattr(self.axes, "GetAxisLabels") else True
            self._static_quality_timer.stop()
            self._atom_glyph_high_quality = True
            if self.atom_glyph_source is not None:
                old_resolution = (
                    int(self.atom_glyph_source.GetThetaResolution()),
                    int(self.atom_glyph_source.GetPhiResolution()),
                )
                self.atom_glyph_source.SetThetaResolution(EXPORT_GLYPH_THETA_RESOLUTION)
                self.atom_glyph_source.SetPhiResolution(EXPORT_GLYPH_PHI_RESOLUTION)
                self.atom_glyph_source.Modified()
            if hasattr(self.axes, "AxisLabelsOff"):
                self.axes.AxisLabelsOff()
            self.orientation_widget.EnabledOff()
            return old_high_quality, old_resolution, old_axes_widget, old_axis_labels

    def _restore_atom_quality_after_export(self, state: tuple[bool, Optional[tuple[int, int]], bool, bool]) -> None:
            old_high_quality, old_resolution, old_axes_widget, old_axis_labels = state
            self._atom_glyph_high_quality = old_high_quality
            if self.atom_glyph_source is not None and old_resolution is not None:
                self.atom_glyph_source.SetThetaResolution(old_resolution[0])
                self.atom_glyph_source.SetPhiResolution(old_resolution[1])
                self.atom_glyph_source.Modified()
            if hasattr(self.axes, "SetAxisLabels"):
                self.axes.SetAxisLabels(old_axis_labels)
            if old_axes_widget:
                self.orientation_widget.EnabledOn()
            else:
                self.orientation_widget.EnabledOff()

    def _collect_label_export_specs(self) -> list[tuple[str, float, float, int]]:
            """Collect visible 2D labels before export without changing their size."""
            if self.molecule is None or not self.label_items:
                return []
            self._update_label_positions()
            specs: list[tuple[str, float, float, int]] = []
            for item in self.label_items:
                if not item.actor.GetVisibility():
                    continue
                x, y = item.actor.GetPosition()
                text = item.mapper.GetInput()
                if not text:
                    continue
                font_size = int(item.mapper.GetTextProperty().GetFontSize())
                specs.append((str(text), float(x), float(y), max(1, font_size)))
            return specs

    def _set_label_actor_visibility(self, visible: bool) -> None:
            for item in self.label_items:
                item.actor.SetVisibility(bool(visible))

    def _vtk_image_to_qimage(self, image: vtk.vtkImageData, rgba: bool) -> QtGui.QImage:
            dims = image.GetDimensions()
            width, height = int(dims[0]), int(dims[1])
            scalars = image.GetPointData().GetScalars()
            comps = int(scalars.GetNumberOfComponents())
            arr = _vtk_to_numpy(scalars).reshape(height, width, comps)
            # VTK image rows are bottom-to-top; QImage expects top-to-bottom rows.
            arr = np.ascontiguousarray(np.flipud(arr))
            if rgba:
                if comps >= 4:
                    out = np.ascontiguousarray(arr[:, :, :4])
                else:
                    alpha = np.full((height, width, 1), 255, dtype=np.uint8)
                    out = np.ascontiguousarray(np.concatenate([arr[:, :, :3], alpha], axis=2))
                qimage = QtGui.QImage(out.data, width, height, int(out.strides[0]), QtGui.QImage.Format_RGBA8888).copy()
            else:
                out = np.ascontiguousarray(arr[:, :, :3])
                qimage = QtGui.QImage(out.data, width, height, int(out.strides[0]), QtGui.QImage.Format_RGB888).copy()
            return qimage

    def _paint_labels_on_qimage(
            self,
            qimage: QtGui.QImage,
            label_specs: list[tuple[str, float, float, int]],
            scale: int,
        ) -> None:
            if not label_specs:
                return
            painter = QtGui.QPainter(qimage)
            try:
                painter.setRenderHint(QtGui.QPainter.TextAntialiasing, True)
                painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
                painter.setPen(QtGui.QColor(0, 0, 0, 255))
                image_height = float(qimage.height())
                for text, x, y, font_size in label_specs:
                    px_size = max(1, int(round(font_size * scale)))
                    font = QtGui.QFont("Arial")
                    font.setBold(True)
                    font.setPixelSize(px_size)
                    painter.setFont(font)
                    qx = float(x) * float(scale)
                    # Display coordinates are bottom-left origin.
                    qy = image_height - 1.0 - float(y) * float(scale)
                    rect_h = max(8.0, px_size * 3.0)
                    rect_w = max(32.0, px_size * max(4.0, 1.2 * len(text)))
                    rect = QtCore.QRectF(qx - rect_w / 2.0, qy - rect_h / 2.0, rect_w, rect_h)
                    painter.drawText(rect, QtCore.Qt.AlignCenter, text)
            finally:
                painter.end()

    def _capture_window_image(self, scale: int, rgba: bool) -> vtk.vtkImageData:
            from molecule_editor.rendering.outlines import scaled_outline_widths

            depth_peeling = bool(self.renderer.GetUseDepthPeeling()) if hasattr(self.renderer, "GetUseDepthPeeling") else False
            fxaa = bool(self.renderer.GetUseFXAA()) if hasattr(self.renderer, "GetUseFXAA") else False
            shadows = bool(self.renderer.GetUseShadows()) if hasattr(self.renderer, "GetUseShadows") else False
            try:
                if hasattr(self.renderer, "UseDepthPeelingOff"):
                    # vtkRenderLargeImage may omit translucent props when interactive
                    # depth peeling is enabled. The large-image pass composites these
                    # correctly with depth peeling temporarily disabled.
                    self.renderer.UseDepthPeelingOff()
                if hasattr(self.renderer, "UseFXAAOff"):
                    self.renderer.UseFXAAOff()
                if hasattr(self.renderer, "UseShadowsOff"):
                    # VTK's shadow pass is tied to the interactive render window and
                    # produces a blank/incomplete large-image result on Windows.
                    self.renderer.UseShadowsOff()
                actors = self.renderer.GetActors() if scale > 1 else ()
                with scaled_outline_widths(actors, scale):
                    return self._capture_window_image_without_depth_peeling(scale, rgba)
            finally:
                if depth_peeling and hasattr(self.renderer, "UseDepthPeelingOn"):
                    self.renderer.UseDepthPeelingOn()
                if fxaa and hasattr(self.renderer, "UseFXAAOn"):
                    self.renderer.UseFXAAOn()
                if shadows and hasattr(self.renderer, "UseShadowsOn"):
                    self.renderer.UseShadowsOn()

    def _capture_window_image_without_depth_peeling(self, scale: int, rgba: bool) -> vtk.vtkImageData:
            if min(self.render_window.GetSize()) < 1:
                raise RuntimeError("画像を取得するには、描画可能な3Dビューを表示してください。")
            large = vtk.vtkRenderLargeImage()
            large.SetInput(self.renderer)
            large.SetMagnification(max(1, int(scale)))
            large.Update()
            image = vtk.vtkImageData()
            image.DeepCopy(large.GetOutput())
            if not rgba:
                return image
            # Render against black and white backgrounds and solve for straight alpha.
            old_bg = tuple(self.renderer.GetBackground())
            old_alpha = self.renderer.GetBackgroundAlpha() if hasattr(self.renderer, "GetBackgroundAlpha") else 1.0
            if hasattr(self.renderer, "SetBackgroundAlpha"):
                self.renderer.SetBackgroundAlpha(1.0)
            self.renderer.SetBackground(0.0, 0.0, 0.0)
            large_black = vtk.vtkRenderLargeImage()
            large_black.SetInput(self.renderer)
            large_black.SetMagnification(max(1, int(scale)))
            large_black.Update()
            black = vtk.vtkImageData()
            black.DeepCopy(large_black.GetOutput())

            self.renderer.SetBackground(1.0, 1.0, 1.0)
            large_white = vtk.vtkRenderLargeImage()
            large_white.SetInput(self.renderer)
            large_white.SetMagnification(max(1, int(scale)))
            large_white.Update()
            white = vtk.vtkImageData()
            white.DeepCopy(large_white.GetOutput())

            self.renderer.SetBackground(*old_bg)
            if hasattr(self.renderer, "SetBackgroundAlpha"):
                self.renderer.SetBackgroundAlpha(old_alpha)

            dims = black.GetDimensions()
            black_np = _vtk_to_numpy(black.GetPointData().GetScalars()).reshape(dims[1], dims[0], -1).astype(np.float32) / 255.0
            white_np = _vtk_to_numpy(white.GetPointData().GetScalars()).reshape(dims[1], dims[0], -1).astype(np.float32) / 255.0
            alpha = 1.0 - np.mean(white_np[..., :3] - black_np[..., :3], axis=2)
            alpha = np.clip(alpha, 0.0, 1.0)
            rgb = np.zeros_like(black_np[..., :3])
            mask = alpha > 1.0e-6
            rgb[mask] = black_np[..., :3][mask] / alpha[mask, None]
            rgb = np.clip(rgb, 0.0, 1.0)
            rgba_np = np.dstack((rgb, alpha)).astype(np.float32)
            rgba_u8 = np.round(rgba_np * 255.0).astype(np.uint8)

            out = vtk.vtkImageData()
            out.SetDimensions(dims)
            out.AllocateScalars(vtk.VTK_UNSIGNED_CHAR, 4)
            out_arr = _vtk_to_numpy(out.GetPointData().GetScalars()).reshape(dims[1], dims[0], 4)
            out_arr[:] = rgba_u8
            return out

    def capture_qimage(self, transparent: bool = False, scale: int = 1) -> QtGui.QImage:
            """Capture the current molecule view as a QImage.

            This is used by clipboard copy and mirrors the high-quality export path
            without writing a file.
            """
            old_bg = self.renderer.GetBackground()
            old_alpha = self.renderer.GetBackgroundAlpha() if hasattr(self.renderer, "GetBackgroundAlpha") else 1.0
            scale = max(1, min(int(scale), 6))
            quality_state = self._set_export_atom_quality()
            render_quality_state = None
            try:
                self.render_window.SetAlphaBitPlanes(1)
                render_quality_state = apply_rendering_quality_preset(self.renderer, self.render_window, "publication_export")
                label_specs = self._collect_label_export_specs()
                self._suppress_labels_for_export = True
                self._set_label_actor_visibility(False)
                image = self._capture_window_image(scale, rgba=transparent)
                qimage = self._vtk_image_to_qimage(image, rgba=transparent)
                self._paint_labels_on_qimage(qimage, label_specs, scale)
                return qimage
            finally:
                self._suppress_labels_for_export = False
                self._restore_atom_quality_after_export(quality_state)
                if render_quality_state is not None:
                    restore_rendering_quality_state(self.renderer, self.render_window, render_quality_state)
                self.renderer.SetBackground(old_bg)
                if hasattr(self.renderer, "SetBackgroundAlpha"):
                    self.renderer.SetBackgroundAlpha(old_alpha)
                self._update_label_positions()
                self._render()

    def save_png(self, path: str, transparent: bool = False, scale: int = 1) -> None:
            old_bg = self.renderer.GetBackground()
            old_alpha = self.renderer.GetBackgroundAlpha() if hasattr(self.renderer, "GetBackgroundAlpha") else 1.0
            scale = max(1, min(int(scale), 6))
            quality_state = self._set_export_atom_quality()
            render_quality_state = None
            label_specs: list[tuple[str, float, float, int]] = []

            try:
                self.render_window.SetAlphaBitPlanes(1)
                render_quality_state = apply_rendering_quality_preset(self.renderer, self.render_window, "publication_export")

                # Keep the visible renderer labels at their normal on-screen size.
                # Capture label positions/sizes, then hide labels from the VTK large-image
                # render and paint scaled labels directly onto the output image.  This avoids
                # the temporary oversized labels from ever being rendered to the visible window.
                label_specs = self._collect_label_export_specs()
                self._suppress_labels_for_export = True
                self._set_label_actor_visibility(False)

                image = self._capture_window_image(scale, rgba=transparent)
                qimage = self._vtk_image_to_qimage(image, rgba=transparent)
                self._paint_labels_on_qimage(qimage, label_specs, scale)
                if not qimage.save(path, "PNG"):
                    raise RuntimeError(f"Failed to save PNG: {path}")
            finally:
                self._suppress_labels_for_export = False
                self._restore_atom_quality_after_export(quality_state)
                if render_quality_state is not None:
                    restore_rendering_quality_state(self.renderer, self.render_window, render_quality_state)
                self.renderer.SetBackground(old_bg)
                if hasattr(self.renderer, "SetBackgroundAlpha"):
                    self.renderer.SetBackgroundAlpha(old_alpha)
                # Restore normal label visibility/size in a single final render.
                self._update_label_positions()
                self._render()
