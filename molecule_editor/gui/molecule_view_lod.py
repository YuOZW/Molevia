from __future__ import annotations

import time
from typing import Tuple

from molecule_editor.config.constants import STATIC_QUALITY_DELAY_MS
from molecule_editor.core.performance import perf_event, perf_traced_method


class InteractionLodMixin:
    """Helpers for temporary low-cost rendering during camera interaction."""

    def _set_interactive_bond_lod_enabled(self, enabled: bool, render: bool = False) -> None:
        enabled = bool(enabled and self.interactive_bond_actors)
        if self._interactive_bond_lod_enabled == enabled:
            return
        self._interactive_bond_lod_enabled = enabled
        for actor in list(self.bond_actors):
            if actor is not None:
                actor.SetVisibility(not enabled)
        for actor in list(self.interactive_bond_actors):
            if actor is not None:
                actor.SetVisibility(enabled)
        if render:
            self._render(source="interactive_bond_lod")

    def _on_interaction_started(self) -> None:
        if hasattr(self, "_begin_camera_interaction"):
            self._begin_camera_interaction()
        self._switch_to_interactive_atom_quality()

    def _switch_to_interactive_atom_quality(self) -> None:
        self._static_quality_timer.stop()
        # GPU outlines are part of the visible surface, including the LOD tubes.
        if self.outline_emphasis_enabled and (
            self.atom_outline_actor is not None or self.crystal_ellipsoid_outline_actor is not None
            or self._figure_atom_outlines or self.bond_outline_actors
        ):
            self._outline_temporarily_hidden = True
            self._set_outline_actors_visible(False, render=False)
        self._set_atom_glyph_resolution(high_quality=False, render=False)
        self._set_interactive_bond_lod_enabled(True, render=False)
        self._render(source="interactive_atom_quality")

    def _on_interaction_finished(self) -> None:
        self._schedule_static_atom_quality()
        if hasattr(self, "_finish_camera_interaction"):
            self._finish_camera_interaction()
        else:
            self._on_camera_changed()


    def _begin_camera_interaction(self) -> None:
        self._camera_interaction_active = True
        perf_event("gui.molecule_view.camera_interaction_started")

    def _finish_camera_interaction(self) -> None:
        self._camera_interaction_active = False
        self._flush_pending_view_center(force=True)
        perf_event("gui.molecule_view.camera_interaction_finished")

    def _emit_view_center_changed(self, center: Tuple[float, float, float], *, source: str, suppressed_count: int = 0) -> None:
        perf_event(
            "gui.molecule_view.view_center_emit",
            source=source,
            suppressed_count=int(suppressed_count),
            interaction_active=bool(self._camera_interaction_active),
        )
        self.view_center_changed.emit(center)

    def _flush_pending_view_center(self, *, force: bool = False) -> None:
        if getattr(self, "_view_center_flush_timer", None) is not None:
            self._view_center_flush_timer.stop()
        decision = self._view_center_throttle.flush(now=time.monotonic())
        if decision.should_emit and decision.center is not None:
            self._emit_view_center_changed(
                decision.center,
                source="forced_flush" if force else "timer_flush",
                suppressed_count=decision.suppressed_count,
            )

    @perf_traced_method("gui.molecule_view.on_camera_changed")
    def _on_camera_changed(self) -> None:
        # VTK interactor callbacks usually render after camera movement.
        # Avoid an additional explicit Render() here to keep rotation FPS high.
        center = self.current_view_center()
        if center is None:
            return
        now = time.monotonic()
        if bool(self._camera_interaction_active):
            # During camera drag, emitting view_center_changed can trigger side
            # panel/bookkeeping work on the GUI thread.  Keep only the latest
            # center and flush once when the drag finishes, so frame pacing is
            # not interrupted by persistence callbacks.
            decision = self._view_center_throttle.defer(center)
            if getattr(self, "_view_center_flush_timer", None) is not None:
                self._view_center_flush_timer.stop()
            perf_event(
                "gui.molecule_view.view_center_emit_deferred_during_drag",
                suppressed_count=int(decision.suppressed_count),
                interaction_active=True,
            )
            return

        decision = self._view_center_throttle.record(
            center,
            now=now,
            force=True,
        )
        if decision.should_emit and decision.center is not None:
            self._emit_view_center_changed(
                decision.center,
                source="camera_changed",
                suppressed_count=decision.suppressed_count,
            )
            return
        perf_event(
            "gui.molecule_view.view_center_emit_throttled",
            wait_ms=float(decision.wait_ms),
            suppressed_count=int(decision.suppressed_count),
            interaction_active=bool(self._camera_interaction_active),
        )
        if getattr(self, "_view_center_flush_timer", None) is not None:
            self._view_center_flush_timer.start(max(1, int(round(decision.wait_ms))))

    def _schedule_static_atom_quality(self) -> None:
        self._static_quality_timer.start(STATIC_QUALITY_DELAY_MS)

    def _switch_to_static_atom_quality(self) -> None:
        if self._vtk_is_shutting_down:
            return
        restore_outline = bool(self.outline_emphasis_enabled and self._outline_temporarily_hidden)
        self._set_interactive_bond_lod_enabled(False, render=False)
        self._set_atom_glyph_resolution(high_quality=True, render=False)
        if restore_outline:
            self._outline_temporarily_hidden = False
            self._set_outline_actors_visible(True, render=False)
        self._render(source="static_atom_quality")
