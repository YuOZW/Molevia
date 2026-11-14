from __future__ import annotations

from typing import Any

from PySide6 import QtCore

from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.core.ux_responsiveness import (
    current_ux_input,
    current_ux_input_metadata,
    ux_input_backlog_depth,
    ux_input_coalesced,
    ux_input_context_from_metadata,
    ux_input_settled,
    ux_input_visual_commit_done,
    ux_input_visual_commit_requested,
)


class RenderRequestCoalescingMixin:
    """Event-loop coalescing for VTK render requests.

    Most view updates only need one visible repaint after the current Qt event has
    finished.  Keeping ``_render`` as the compatibility entry point lets older
    call sites request a repaint without forcing VTK ``Render()`` immediately.
    Explicit export/capture code can pass ``immediate=True`` to flush the pending
    request and render synchronously.
    """

    def _init_render_coalescing(self) -> None:
        self._render_pending = False
        self._render_pending_count = 0
        self._render_pending_sources: set[str] = set()
        self._render_pending_input_contexts: dict[str, dict[str, Any]] = {}
        self._render_coalescing_enabled = True
        timer = QtCore.QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self._flush_pending_render)
        self._render_coalesce_timer = timer

    def _render(self, *, immediate: bool = False, source: str = "render") -> None:
        if immediate or not bool(getattr(self, "_render_coalescing_enabled", True)):
            self._flush_pending_render(force=True, source=source)
            return
        timer = getattr(self, "_render_coalesce_timer", None)
        if timer is None:
            self._render_now(source=source, coalesced_count=1)
            return
        self._render_pending = True
        self._render_pending_count = int(getattr(self, "_render_pending_count", 0)) + 1
        input_metadata = current_ux_input_metadata()
        input_id = str(input_metadata.get("input_id") or "")
        if input_id:
            try:
                self._render_pending_input_contexts[input_id] = dict(input_metadata)
            except Exception:
                self._render_pending_input_contexts = {input_id: dict(input_metadata)}
        try:
            self._render_pending_sources.add(str(source))
        except Exception:
            pass
        if not timer.isActive():
            timer.start(0)
        pending_count = int(getattr(self, "_render_pending_count", 0))
        ux_input_visual_commit_requested(source=source, pending_count=pending_count)
        ux_input_backlog_depth(pending_count, queue="render", source=source)
        if pending_count > 1:
            ux_input_coalesced(pending_count - 1, source=source, queue="render")
        perf_event(
            "gui.molecule_view.render_request_queued",
            source=source,
            pending_count=pending_count,
        )

    def _flush_pending_render(self, *, force: bool = False, source: str = "timer") -> None:
        if bool(getattr(self, "_vtk_is_shutting_down", False)):
            self._clear_pending_render_request()
            return
        pending = bool(getattr(self, "_render_pending", False))
        if not pending and not force:
            return
        timer = getattr(self, "_render_coalesce_timer", None)
        if timer is not None and timer.isActive():
            timer.stop()
        count = max(1, int(getattr(self, "_render_pending_count", 0) or 1))
        sources = tuple(sorted(getattr(self, "_render_pending_sources", set()) or ()))
        input_contexts = tuple(dict(value) for value in getattr(self, "_render_pending_input_contexts", {}).values())
        if force and not input_contexts:
            current_metadata = current_ux_input_metadata()
            if current_metadata.get("input_id"):
                input_contexts = (dict(current_metadata),)
        self._clear_pending_render_request()
        self._render_now(source=source, coalesced_count=count, sources=sources, input_contexts=input_contexts)

    def _clear_pending_render_request(self) -> None:
        self._render_pending = False
        self._render_pending_count = 0
        try:
            self._render_pending_sources.clear()
        except Exception:
            self._render_pending_sources = set()
        try:
            self._render_pending_input_contexts.clear()
        except Exception:
            self._render_pending_input_contexts = {}

    def _render_now(self, *, source: str = "render", coalesced_count: int = 1, sources: tuple[str, ...] = (), input_contexts: tuple[dict[str, Any], ...] = ()) -> None:
        with perf_span(
            "gui.molecule_view.render",
            source=source,
            coalesced_count=int(coalesced_count),
            sources=",".join(sources),
        ):
            perf_event(
                "gui.molecule_view.render_flushed",
                source=source,
                coalesced_count=int(coalesced_count),
                sources=",".join(sources),
            )
            self._render_impl()
            emitted = False
            for input_metadata in input_contexts:
                with ux_input_context_from_metadata(input_metadata):
                    ux_input_visual_commit_done(source=source, coalesced_count=int(coalesced_count), sources=",".join(sources))
                    if str(input_metadata.get("input_type") or "") == "viewport_drag":
                        context = current_ux_input()
                        if context is not None and bool(context.metadata.get("release_seen")):
                            ux_input_settled(surface="viewport_render_after_release", source=source)
                    else:
                        ux_input_settled(surface="viewport_render", source=source)
                    emitted = True
            if not emitted:
                ux_input_visual_commit_done(source=source, coalesced_count=int(coalesced_count), sources=",".join(sources))
