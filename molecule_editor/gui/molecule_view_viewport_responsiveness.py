from __future__ import annotations

"""Viewport input responsiveness helpers for VTKMoleculeView.

The Qt/VTK canvas is special because camera interaction spans several Qt
mouse events while VTK may render from inside its C++ interactor style.  This
mixin keeps one UX input transaction alive for a drag gesture, so
``responsiveness_summary.csv`` reports the gesture the user actually performed
instead of one tiny row per MouseMove event.
"""

from typing import Any
import os
import time

from PySide6 import QtCore, QtGui

from molecule_editor.core.performance import perf_event
from molecule_editor.core.ux_responsiveness import (
    UxInputContext,
    current_ux_input,
    ux_input_accepted,
    ux_input_backlog_depth,
    ux_input_begin,
    ux_input_context,
    ux_input_blocked,
    ux_input_coalesced,
    ux_input_dropped,
    ux_input_first_feedback,
    ux_input_settled,
    ux_input_settled_if_no_pending,
    ux_input_state_commit,
    ux_input_visual_commit_done,
    ux_input_visual_commit_requested,
)

_VIEWPORT_DRAG_BUTTONS = (
    QtCore.Qt.MouseButton.LeftButton
    | QtCore.Qt.MouseButton.MiddleButton
    | QtCore.Qt.MouseButton.RightButton
)


def _event_name(event: QtCore.QEvent) -> str:
    try:
        return QtCore.QEvent.Type(event.type()).name
    except Exception:
        return str(int(event.type()))


def _mouse_button_name(button: QtCore.Qt.MouseButton) -> str:
    if button == QtCore.Qt.MouseButton.LeftButton:
        return "left"
    if button == QtCore.Qt.MouseButton.MiddleButton:
        return "middle"
    if button == QtCore.Qt.MouseButton.RightButton:
        return "right"
    return str(int(button))


def _modifiers_label(modifiers: QtCore.Qt.KeyboardModifier) -> str:
    labels: list[str] = []
    if modifiers & QtCore.Qt.KeyboardModifier.AltModifier:
        labels.append("alt")
    if modifiers & QtCore.Qt.KeyboardModifier.ControlModifier:
        labels.append("ctrl")
    if modifiers & QtCore.Qt.KeyboardModifier.ShiftModifier:
        labels.append("shift")
    return "+".join(labels)


def _viewport_drag_frame_clock_interval_ms() -> int:
    raw = os.environ.get("MOLEVIA_VIEWPORT_DRAG_FRAME_CLOCK_MS", "16")
    try:
        value = int(round(float(raw)))
    except Exception:
        value = 16
    return max(8, min(value, 80))


def _now_ms() -> float:
    return time.perf_counter() * 1000.0


class ViewportResponsivenessMixin:
    """Retained UX transactions for viewport drag/wheel interactions."""

    def _init_viewport_responsiveness(self) -> None:
        self._viewport_input_context: UxInputContext | None = None
        self._viewport_input_event_count = 0
        self._viewport_input_move_count = 0
        self._viewport_input_coalesced_moves = 0
        self._viewport_input_dropped_moves = 0
        self._viewport_input_release_seen = False
        self._viewport_input_name = ""
        self._viewport_drag_last_visual_commit_ms = 0.0
        self._viewport_drag_frame_clock_interval_ms = _viewport_drag_frame_clock_interval_ms()
        self._viewport_drag_frame_clock = QtCore.QTimer(self)
        self._viewport_drag_frame_clock.setSingleShot(False)
        try:
            self._viewport_drag_frame_clock.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        except Exception:
            pass
        self._viewport_drag_frame_clock.timeout.connect(self._flush_viewport_drag_frame_clock)

    def _viewport_responsiveness_context_for_qt_event(self, event: QtCore.QEvent) -> UxInputContext | None:
        """Return the retained input context to use while Qt dispatches *event*.

        Called from ``MoleviaApplication.notify`` before Qt dispatches the event,
        so the returned context is current while VTK's event handler, interactor
        callbacks, render coalescing, and camera callbacks run.
        """

        event_name = _event_name(event)
        if event_name == "Wheel":
            return self._begin_viewport_wheel_context(event)
        if not isinstance(event, QtGui.QMouseEvent):
            return None
        if event_name == "MouseButtonPress":
            button = event.button()
            if button & _VIEWPORT_DRAG_BUTTONS:
                return self._begin_viewport_drag_context(event)
            return None
        if event_name == "MouseMove":
            context = getattr(self, "_viewport_input_context", None)
            if context is not None:
                return context
            buttons = event.buttons()
            if buttons & _VIEWPORT_DRAG_BUTTONS:
                return self._begin_viewport_drag_context(event, inferred=True)
            return None
        if event_name == "MouseButtonRelease":
            return getattr(self, "_viewport_input_context", None)
        return None

    def _begin_viewport_drag_context(self, event: QtGui.QMouseEvent, *, inferred: bool = False) -> UxInputContext:
        existing = getattr(self, "_viewport_input_context", None)
        if existing is not None and not getattr(existing, "settled", False):
            return existing
        button = event.button()
        if inferred and button == QtCore.Qt.MouseButton.NoButton:
            buttons = event.buttons()
            if buttons & QtCore.Qt.MouseButton.RightButton:
                button = QtCore.Qt.MouseButton.RightButton
            elif buttons & QtCore.Qt.MouseButton.MiddleButton:
                button = QtCore.Qt.MouseButton.MiddleButton
            else:
                button = QtCore.Qt.MouseButton.LeftButton
        mods = event.modifiers()
        button_label = _mouse_button_name(button)
        mods_label = _modifiers_label(mods)
        input_name = f"{mods_label + '+' if mods_label else ''}{button_label}_drag"
        context = ux_input_begin(
            "viewport_drag",
            input_name=input_name,
            source="VTKMoleculeView.viewport",
            object_name=str(getattr(getattr(self, "vtk_widget", None), "objectName", lambda: "")() or "molecule_view_canvas"),
            inferred_press=bool(inferred),
            settle_policy="manual_release",
            frame_clock_enabled=True,
            frame_clock_interval_ms=int(getattr(self, "_viewport_drag_frame_clock_interval_ms", 16)),
        )
        self._viewport_input_context = context
        self._viewport_input_event_count = 0
        self._viewport_input_move_count = 0
        self._viewport_input_coalesced_moves = 0
        self._viewport_input_dropped_moves = 0
        self._viewport_input_release_seen = False
        self._viewport_input_name = input_name
        perf_event(
            "gui.molecule_view.viewport_drag_started",
            input_name=input_name,
            inferred_press=bool(inferred),
            frame_clock_interval_ms=int(getattr(self, "_viewport_drag_frame_clock_interval_ms", 16)),
        )
        self._start_viewport_drag_frame_clock()
        return context

    def _begin_viewport_wheel_context(self, event: QtCore.QEvent) -> UxInputContext:
        context = ux_input_begin(
            "viewport_wheel",
            input_name="wheel_zoom",
            source="VTKMoleculeView.viewport",
            object_name=str(getattr(getattr(self, "vtk_widget", None), "objectName", lambda: "")() or "molecule_view_canvas"),
        )
        return context

    def _viewport_before_qt_event(self, event: QtCore.QEvent) -> None:
        context = current_ux_input()
        if context is None:
            return
        event_name = _event_name(event)
        self._viewport_input_event_count = int(getattr(self, "_viewport_input_event_count", 0)) + 1
        ux_input_accepted(surface="viewport_qt_event", event_name=event_name)
        ux_input_first_feedback(surface="viewport_event_dispatch", event_name=event_name)
        ux_input_backlog_depth(1, queue="viewport_event", event_name=event_name)
        if event_name == "MouseMove":
            self._viewport_input_move_count = int(getattr(self, "_viewport_input_move_count", 0)) + 1
            # Camera drags should not build an unbounded queue.  VTK applies the
            # latest mouse position synchronously, while expensive side-panel and
            # view-center emissions are throttled.  Record older move updates as
            # coalesced/dropped from the responsiveness perspective.
            if self._viewport_input_move_count > 1:
                self._viewport_input_coalesced_moves += 1
                self._viewport_input_dropped_moves += 1
                ux_input_coalesced(1, queue="viewport_drag", event_name=event_name)
                ux_input_dropped(1, reason="stale_viewport_drag_update_superseded", queue="viewport_drag")
        if event_name in {"MouseMove", "Wheel"}:
            ux_input_visual_commit_requested(surface="viewport", event_name=event_name)
        if event_name == "MouseButtonRelease":
            self._viewport_input_release_seen = True
            context.metadata["release_seen"] = True

    def _viewport_after_qt_event(self, event: QtCore.QEvent, *, exception: bool = False) -> None:
        context = current_ux_input()
        if context is None:
            return
        event_name = _event_name(event)
        if exception:
            ux_input_blocked(reason="viewport_qt_event_exception", event_name=event_name)
        ux_input_state_commit(
            surface="viewport_camera_state",
            event_name=event_name,
            move_count=int(getattr(self, "_viewport_input_move_count", 0)),
        )
        if event_name in {"MouseMove", "Wheel"}:
            ux_input_visual_commit_done(surface="viewport", event_name=event_name)
            if event_name == "MouseMove":
                self._record_viewport_drag_visual_commit()
        if event_name == "Wheel":
            ux_input_settled(surface="viewport_wheel", event_name=event_name)
            return
        if event_name == "MouseButtonRelease":
            # Guarantee a final frame after button-up so the final camera state is
            # visible and measured even when the last MouseMove was coalesced by
            # Qt/VTK.  The render mixin settles released viewport drags after the
            # associated visual commit completes.
            self._flush_viewport_drag_frame_clock(force=True, final=True)
            ux_input_settled_if_no_pending(context, surface="viewport_drag_release", event_name=event_name)
            self._clear_viewport_input_context_if_settled(context)


    def _start_viewport_drag_frame_clock(self) -> None:
        timer = getattr(self, "_viewport_drag_frame_clock", None)
        if timer is None:
            return
        interval = int(getattr(self, "_viewport_drag_frame_clock_interval_ms", 16) or 16)
        self._viewport_drag_last_visual_commit_ms = _now_ms()
        if not timer.isActive():
            timer.start(max(8, interval))
        perf_event("gui.molecule_view.viewport_drag_frame_clock_started", interval_ms=interval)

    def _stop_viewport_drag_frame_clock(self) -> None:
        timer = getattr(self, "_viewport_drag_frame_clock", None)
        if timer is not None and timer.isActive():
            timer.stop()
            perf_event("gui.molecule_view.viewport_drag_frame_clock_stopped")

    def _record_viewport_drag_visual_commit(self) -> None:
        self._viewport_drag_last_visual_commit_ms = _now_ms()

    def _flush_viewport_drag_frame_clock(self, *, force: bool = False, final: bool = False) -> None:
        context = getattr(self, "_viewport_input_context", None)
        if context is None or getattr(context, "settled", False):
            self._stop_viewport_drag_frame_clock()
            return
        if str(getattr(context, "input_type", "")) != "viewport_drag":
            self._stop_viewport_drag_frame_clock()
            return
        now_ms = _now_ms()
        interval = int(getattr(self, "_viewport_drag_frame_clock_interval_ms", 16) or 16)
        last_ms = float(getattr(self, "_viewport_drag_last_visual_commit_ms", 0.0) or 0.0)
        if not force and last_ms > 0.0 and (now_ms - last_ms) < max(8, interval):
            return
        with ux_input_context(context):
            source = "viewport_drag_final_frame" if final else "viewport_drag_frame_clock"
            ux_input_visual_commit_requested(surface=source, frame_clock=True, interval_ms=interval)
            ux_input_backlog_depth(1, queue="viewport_frame_clock", source=source)
            if hasattr(self, "_render"):
                try:
                    self._render(immediate=True, source=source)
                except TypeError:
                    self._render(source=source)
            else:
                ux_input_visual_commit_done(surface=source, frame_clock=True, interval_ms=interval)
                if bool(context.metadata.get("release_seen")):
                    ux_input_settled(surface=source, frame_clock=True)
            self._record_viewport_drag_visual_commit()
            perf_event(
                "gui.molecule_view.viewport_drag_frame_clock_flush",
                source=source,
                force=bool(force),
                final=bool(final),
                interval_ms=interval,
            )

    def _clear_viewport_input_context_if_settled(self, context: UxInputContext | None = None) -> None:
        current = getattr(self, "_viewport_input_context", None)
        if context is None:
            context = current
        if context is not None and (getattr(context, "settled", False) or "settled" in getattr(context, "phase_times", {})):
            if current is context:
                self._viewport_input_context = None
            self._viewport_input_event_count = 0
            self._viewport_input_move_count = 0
            self._viewport_input_coalesced_moves = 0
            self._viewport_input_dropped_moves = 0
            self._viewport_input_release_seen = False
            self._viewport_input_name = ""
            self._viewport_drag_last_visual_commit_ms = 0.0
            self._stop_viewport_drag_frame_clock()
