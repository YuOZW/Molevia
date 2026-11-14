from __future__ import annotations

from typing import Optional

from molecule_editor.core.arrays import molecule_positions
from molecule_editor.utils.lazy_numpy import np
from molecule_editor.utils.lazy_vtk import vtk


class ArrowOverlayMixin:
    def set_force_arrows(
            self,
            forces: Optional[object],
            visible: bool = True,
            scale_mode: str = "normalized",
            absolute_scale: float = 1.0,
            max_length: float = 5.0,
        ) -> None:
            """Display vectors as 3D arrows.

            scale_mode:
                "normalized" -> normalize arrow lengths within the current structure.
                "absolute"   -> use vectors multiplied by absolute_scale.
            """
            if forces is None:
                self.force_vectors = None
                self.force_arrows_visible = False
                self.clear_force_arrows()
                return
            arr = np.asarray(forces, dtype=np.float64)
            if arr.ndim != 2 or arr.shape[1] != 3 or arr.size == 0:
                self.force_vectors = None
                self.force_arrows_visible = False
                self.clear_force_arrows()
                return
            self.force_vectors = arr
            self.force_arrows_visible = bool(visible)
            self.arrow_scale_mode = "absolute" if scale_mode == "absolute" else "normalized"
            try:
                self.arrow_absolute_scale = max(0.0, float(absolute_scale))
            except Exception:
                self.arrow_absolute_scale = 1.0
            try:
                self.arrow_max_length = max(0.0, float(max_length))
            except Exception:
                self.arrow_max_length = 5.0
            if self.force_arrow_actor is not None:
                self.renderer.RemoveActor(self.force_arrow_actor)
                self.force_arrow_actor = None
            if self.force_arrows_visible:
                self._build_force_arrow_actor()
            self._render()

    def set_force_arrows_visible(self, visible: bool) -> None:
            self.force_arrows_visible = bool(visible)
            if not self.force_arrows_visible:
                self.clear_force_arrows()
                return
            if self.force_vectors is not None:
                self._build_force_arrow_actor()
                self._render()

    def clear_force_arrows(self, *, render: bool = True) -> None:
            force_actor = getattr(self, "force_arrow_actor", None)
            had_overlay = force_actor is not None or getattr(self, "force_vectors", None) is not None or bool(getattr(self, "force_arrows_visible", False))
            self.force_arrows_visible = False
            self.force_vectors = None
            if force_actor is not None:
                renderer = getattr(self, "renderer", None)
                if renderer is not None and hasattr(renderer, "RemoveActor"):
                    renderer.RemoveActor(force_actor)
                self.force_arrow_actor = None
            if had_overlay:
                sync_layers = getattr(self, "_sync_scene_layers", None)
                if callable(sync_layers):
                    sync_layers()
                if render:
                    render_fn = getattr(self, "_render", None)
                    if callable(render_fn):
                        render_fn()

    def clear_structure_specific_vector_overlays(self, *, render: bool = True) -> None:
            """Clear vector overlays whose vectors belong to the displayed molecule.

            Force, vibration-direction, overlay-difference and dipole arrows are
            stored on the view as actor/vector state.  That state must not be
            carried across molecule switches; callers that keep an enabled UI
            preference can reapply the overlay after the new molecule becomes
            current.
            """
            force_actor = getattr(self, "force_arrow_actor", None)
            dipole_actor = getattr(self, "dipole_arrow_actor", None)
            had_overlay = (
                force_actor is not None
                or getattr(self, "force_vectors", None) is not None
                or bool(getattr(self, "force_arrows_visible", False))
                or dipole_actor is not None
                or getattr(self, "dipole_vector", None) is not None
                or bool(getattr(self, "dipole_arrow_visible", False))
            )
            renderer = getattr(self, "renderer", None)
            if force_actor is not None:
                if renderer is not None and hasattr(renderer, "RemoveActor"):
                    renderer.RemoveActor(force_actor)
                self.force_arrow_actor = None
            self.force_vectors = None
            self.force_arrows_visible = False
            if dipole_actor is not None:
                if renderer is not None and hasattr(renderer, "RemoveActor"):
                    renderer.RemoveActor(dipole_actor)
                self.dipole_arrow_actor = None
            self.dipole_vector = None
            self.dipole_arrow_visible = False
            if had_overlay:
                sync_layers = getattr(self, "_sync_scene_layers", None)
                if callable(sync_layers):
                    sync_layers()
                if render:
                    render_fn = getattr(self, "_render", None)
                    if callable(render_fn):
                        render_fn()

    def set_dipole_arrow(
            self,
            vector: Optional[object],
            *,
            visible: bool = True,
            scale: float = 0.35,
            max_length: float = 8.0,
        ) -> None:
            """Display a single molecular dipole arrow in Debye-based direction.

            The vector is drawn from the molecule center.  This is a visualization
            overlay and does not modify the molecular geometry.
            """
            if self.dipole_arrow_actor is not None:
                self.renderer.RemoveActor(self.dipole_arrow_actor)
                self.dipole_arrow_actor = None
            if vector is None or not visible:
                self.dipole_vector = None
                self.dipole_arrow_visible = False
                self._sync_scene_layers()
                self._render()
                return
            arr = np.asarray(vector, dtype=np.float64).reshape(-1)
            if arr.size < 3 or not np.all(np.isfinite(arr[:3])):
                self.dipole_vector = None
                self.dipole_arrow_visible = False
                self._sync_scene_layers()
                self._render()
                return
            vec = arr[:3]
            norm = float(np.linalg.norm(vec))
            if norm <= 1.0e-12:
                self.dipole_vector = None
                self.dipole_arrow_visible = False
                self._sync_scene_layers()
                self._render()
                return
            self.dipole_vector = vec
            self.dipole_arrow_visible = bool(visible)
            self._build_dipole_arrow_actor(float(scale), float(max_length))
            self._sync_scene_layers()
            self._render()

    def clear_dipole_arrow(self, *, render: bool = True) -> None:
            dipole_actor = getattr(self, "dipole_arrow_actor", None)
            had_overlay = dipole_actor is not None or getattr(self, "dipole_vector", None) is not None or bool(getattr(self, "dipole_arrow_visible", False))
            self.dipole_vector = None
            self.dipole_arrow_visible = False
            if dipole_actor is not None:
                renderer = getattr(self, "renderer", None)
                if renderer is not None and hasattr(renderer, "RemoveActor"):
                    renderer.RemoveActor(dipole_actor)
                self.dipole_arrow_actor = None
            if had_overlay:
                sync_layers = getattr(self, "_sync_scene_layers", None)
                if callable(sync_layers):
                    sync_layers()
                if render:
                    render_fn = getattr(self, "_render", None)
                    if callable(render_fn):
                        render_fn()

    def _build_dipole_arrow_actor(self, scale: float = 0.35, max_length: float = 8.0) -> None:
            if self.molecule is None or not self.molecule.atoms or self.dipole_vector is None:
                return
            center = self._molecule_weighted_center()
            if center is None:
                return
            vec = np.asarray(self.dipole_vector, dtype=np.float64)
            norm = float(np.linalg.norm(vec))
            if not np.isfinite(norm) or norm <= 1.0e-12:
                return
            length = min(max(0.2, norm * max(0.01, float(scale))), max(0.2, float(max_length)))
            scaled_vec = vec / norm * length

            points = vtk.vtkPoints()
            points.InsertNextPoint(float(center[0]), float(center[1]), float(center[2]))
            vectors = vtk.vtkDoubleArray()
            vectors.SetNumberOfComponents(3)
            vectors.SetName("DipoleVector")
            vectors.InsertNextTuple3(float(scaled_vec[0]), float(scaled_vec[1]), float(scaled_vec[2]))
            poly = vtk.vtkPolyData()
            poly.SetPoints(points)
            poly.GetPointData().SetVectors(vectors)

            arrow = vtk.vtkArrowSource()
            arrow.SetTipResolution(32)
            arrow.SetShaftResolution(20)
            arrow.SetTipLength(0.30)
            arrow.SetTipRadius(0.06 / max(length, 1.0e-6))
            arrow.SetShaftRadius(0.018 / max(length, 1.0e-6))

            glyph = vtk.vtkGlyph3D()
            glyph.SetSourceConnection(arrow.GetOutputPort())
            glyph.SetInputData(poly)
            glyph.SetVectorModeToUseVector()
            glyph.SetScaleModeToScaleByVector()
            glyph.OrientOn()
            glyph.SetScaleFactor(1.0)
            glyph.Update()

            mapper = vtk.vtkPolyDataMapper()
            mapper.SetInputConnection(glyph.GetOutputPort())
            actor = vtk.vtkActor()
            actor.SetMapper(mapper)
            actor.GetProperty().SetColor(0.0, 0.45, 1.0)
            actor.GetProperty().SetOpacity(0.90)
            self.renderer.AddActor(actor)
            self.dipole_arrow_actor = actor

    def _build_force_arrow_actor(self) -> None:
            if self.molecule is None or not self.molecule.atoms or self.force_vectors is None:
                return

            positions = molecule_positions(self.molecule, dtype=np.float64)
            forces = np.asarray(self.force_vectors, dtype=np.float64)
            n = min(len(positions), len(forces))
            if n <= 0:
                return
            positions = positions[:n]
            forces = forces[:n]
            norms = np.linalg.norm(forces, axis=1)
            valid = np.isfinite(norms) & (norms > 0.0)
            if not np.any(valid):
                return

            positions = positions[valid]
            forces = forces[valid]
            norms = norms[valid]
            max_norm = float(np.max(norms))
            if max_norm <= 0.0:
                return

            if self.arrow_scale_mode == "absolute":
                scale = max(0.0, float(self.arrow_absolute_scale))
                scaled_vectors = forces * scale
            else:
                bounds_min = positions.min(axis=0)
                bounds_max = positions.max(axis=0)
                span = float(np.linalg.norm(bounds_max - bounds_min))
                if not np.isfinite(span) or span <= 1.0e-9:
                    span = 5.0
                arrow_max_len = max(0.4, span * 0.12)
                scaled_vectors = forces / max_norm * arrow_max_len

            scaled_norms = np.linalg.norm(scaled_vectors, axis=1)
            valid_scaled = np.isfinite(scaled_norms) & (scaled_norms > 0.0)
            if not np.any(valid_scaled):
                return
            positions = positions[valid_scaled]
            scaled_vectors = scaled_vectors[valid_scaled]
            scaled_norms = scaled_norms[valid_scaled]

            max_len = float(self.arrow_max_length)
            if np.isfinite(max_len) and max_len > 0.0:
                too_long = scaled_norms > max_len
                if np.any(too_long):
                    scale_factors = np.ones_like(scaled_norms)
                    scale_factors[too_long] = max_len / scaled_norms[too_long]
                    scaled_vectors = scaled_vectors * scale_factors[:, None]

            points = vtk.vtkPoints()
            vectors = vtk.vtkDoubleArray()
            vectors.SetNumberOfComponents(3)
            vectors.SetName("ForceVectors")
            for p, v in zip(positions, scaled_vectors):
                points.InsertNextPoint(float(p[0]), float(p[1]), float(p[2]))
                vectors.InsertNextTuple3(float(v[0]), float(v[1]), float(v[2]))

            poly = vtk.vtkPolyData()
            poly.SetPoints(points)
            poly.GetPointData().SetVectors(vectors)

            max_display_len = float(np.max(np.linalg.norm(scaled_vectors, axis=1)))
            if not np.isfinite(max_display_len) or max_display_len <= 0.0:
                return

            # Actual glyph radius = source radius * vector length.  Shrink the
            # source radius when long absolute-scaled arrows would exceed the cap.
            shaft_radius = min(0.025, self.arrow_max_shaft_radius / max_display_len)
            tip_radius = min(0.080, self.arrow_max_tip_radius / max_display_len)

            arrow = vtk.vtkArrowSource()
            arrow.SetTipResolution(24)
            arrow.SetShaftResolution(16)
            arrow.SetTipLength(0.28)
            arrow.SetTipRadius(max(0.001, tip_radius))
            arrow.SetShaftRadius(max(0.0005, shaft_radius))

            glyph = vtk.vtkGlyph3D()
            glyph.SetSourceConnection(arrow.GetOutputPort())
            glyph.SetInputData(poly)
            glyph.SetVectorModeToUseVector()
            glyph.SetScaleModeToScaleByVector()
            glyph.OrientOn()
            glyph.SetScaleFactor(1.0)
            glyph.Update()

            mapper = vtk.vtkPolyDataMapper()
            mapper.SetInputConnection(glyph.GetOutputPort())

            actor = vtk.vtkActor()
            actor.SetMapper(mapper)
            actor.GetProperty().SetColor(1.0, 0.28, 0.0)
            actor.GetProperty().SetOpacity(0.85)
            self.renderer.AddActor(actor)
            self.force_arrow_actor = actor
            self._sync_scene_layers()

    def set_force_interactive_atom_quality(self, enabled: bool) -> None:
            """Keep atom glyphs at interactive quality during transient animation."""
            self._force_interactive_atom_quality = bool(enabled)
            if enabled:
                self._atom_glyph_high_quality = False
                self._static_quality_timer.stop()
            else:
                self._atom_glyph_high_quality = True
