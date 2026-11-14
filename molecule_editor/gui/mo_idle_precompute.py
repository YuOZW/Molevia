from __future__ import annotations

"""Idle-time orchestration for nearby molecular-orbital cache precomputation.

Only one background orbital is submitted at a time and the same single-heavy-
worker controller is shared with foreground requests.  User input postpones the
next submission; an already-running native kernel is not force-cancelled because
that would require unsafe interruption inside the optional C++ extension.
"""

import os
from typing import Any, Mapping, Sequence

from PySide6 import QtCore

from molecule_editor.core.mo_idle_precompute import plan_idle_mo_precompute
from molecule_editor.core.models import Molecule
from molecule_editor.core.performance import perf_event
from molecule_editor.gui.mo_compute_worker import MoComputeController, MoComputeResult


_DEFAULT_IDLE_DELAY_MS = 1200
_MIN_IDLE_DELAY_MS = 250
_USER_INPUT_EVENTS = frozenset(
    {
        QtCore.QEvent.Type.MouseButtonPress,
        QtCore.QEvent.Type.MouseButtonRelease,
        QtCore.QEvent.Type.MouseMove,
        QtCore.QEvent.Type.Wheel,
        QtCore.QEvent.Type.KeyPress,
        QtCore.QEvent.Type.KeyRelease,
        QtCore.QEvent.Type.TouchBegin,
        QtCore.QEvent.Type.TouchUpdate,
    }
)


def _idle_delay_ms() -> int:
    raw = os.environ.get("MOLEVIA_MO_PREFETCH_IDLE_MS", "").strip()
    if raw:
        try:
            return max(_MIN_IDLE_DELAY_MS, int(raw))
        except ValueError:
            pass
    return _DEFAULT_IDLE_DELAY_MS


class MoIdlePrecomputeScheduler(QtCore.QObject):
    """Submit nearby MO grids one-at-a-time after a quiet UI interval."""

    def __init__(
        self,
        parent: QtCore.QObject,
        controller: MoComputeController,
        *,
        idle_delay_ms: int | None = None,
    ) -> None:
        super().__init__(parent)
        self._window = parent
        self._controller = controller
        self._idle_delay_ms = max(_MIN_IDLE_DELAY_MS, int(idle_delay_ms or _idle_delay_ms()))
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self._idle_delay_ms)
        self._timer.timeout.connect(self._try_start_next)
        self._controller.prefetchFinished.connect(self._on_prefetch_finished)
        self._molecule: Molecule | None = None
        self._grid_options: dict[str, Any] = {}
        self._candidates: list[dict[str, Any]] = []
        self._active_prefetch_id: int | None = None
        self._application = QtCore.QCoreApplication.instance()
        if self._application is not None:
            self._application.installEventFilter(self)

    def arm(
        self,
        mol: Molecule,
        current: Mapping[str, Any],
        orbitals: Sequence[Mapping[str, Any]],
        grid_options: Mapping[str, Any],
        *,
        limit: int = 4,
    ) -> None:
        """Replace the pending idle plan with neighbours of ``current``."""

        self._timer.stop()
        self._molecule = mol
        self._grid_options = dict(grid_options)
        self._candidates = plan_idle_mo_precompute(current, orbitals, limit=limit)
        self._active_prefetch_id = None
        if self._candidates:
            perf_event(
                "mo.prefetch_plan",
                current_mo=current.get("index"),
                spin=current.get("spin") or current.get("spin_label"),
                count=len(self._candidates),
            )
            self._timer.start()

    def note_foreground_request(self) -> None:
        """Drop future idle candidates so foreground work is always next."""

        self._timer.stop()
        self._candidates.clear()
        perf_event("mo.prefetch_foreground_priority")

    def cancel(self, *, invalidate_active: bool = True) -> None:
        self._timer.stop()
        self._candidates.clear()
        self._molecule = None
        self._active_prefetch_id = None
        if invalidate_active:
            self._controller.cancel_prefetch()

    def shutdown(self) -> None:
        self.cancel(invalidate_active=True)
        app = self._application
        self._application = None
        if app is not None:
            try:
                app.removeEventFilter(self)
            except Exception:
                pass

    def eventFilter(self, watched: object, event: QtCore.QEvent) -> bool:  # noqa: N802 - Qt API
        if self._candidates and event.type() in _USER_INPUT_EVENTS:
            # Do not start another background orbital until the UI has been quiet
            # for a complete idle interval after the latest user input.
            self._timer.start(self._idle_delay_ms)
        return super().eventFilter(watched, event)

    def _document_is_current(self) -> bool:
        mol = self._molecule
        if mol is None:
            return False
        view = getattr(self._window, "view", None)
        if view is None:
            return True
        return getattr(view, "molecule", None) is mol

    @QtCore.Slot()
    def _try_start_next(self) -> None:
        mol = self._molecule
        if mol is None or not self._candidates:
            return
        if not self._document_is_current():
            self.cancel(invalidate_active=True)
            return
        if self._controller.is_running():
            self._timer.start(self._idle_delay_ms)
            return

        candidate = self._candidates.pop(0)
        try:
            submission = self._controller.prefetch(mol, candidate, self._grid_options)
        except Exception as exc:
            perf_event("mo.prefetch_error", error=f"{type(exc).__name__}: {exc}")
            self._schedule_next()
            return

        if submission.cache_hit:
            perf_event(
                "mo.prefetch_skip_cached",
                mo_index=submission.cache_key.orbital_index,
                spin=submission.cache_key.spin,
            )
            self._schedule_next()
            return
        if submission.deferred:
            self._candidates.insert(0, candidate)
            self._timer.start(self._idle_delay_ms)
            return
        if submission.started:
            self._active_prefetch_id = submission.request_id

    @QtCore.Slot(object)
    def _on_prefetch_finished(self, raw_result: object) -> None:
        if not isinstance(raw_result, MoComputeResult) or raw_result.purpose != "prefetch":
            return
        if self._active_prefetch_id is not None and raw_result.request_id != self._active_prefetch_id:
            return
        self._active_prefetch_id = None

        if not self._document_is_current():
            # The controller may safely cache a valid result even if UI intent has
            # moved on.  Idle precomputation is stricter: a closed/switched-away
            # document must not retain a result produced solely by this plan.
            self._controller.cache.remove(raw_result.cache_key)
            self.cancel(invalidate_active=False)
            return
        if raw_result.error:
            perf_event("mo.prefetch_error", request_id=raw_result.request_id, error=raw_result.error)
        self._schedule_next()

    def _schedule_next(self) -> None:
        if self._candidates and self._molecule is not None:
            self._timer.start(self._idle_delay_ms)
