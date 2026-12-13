from __future__ import annotations

"""Policy-controlled prewarming for the lazy VTK molecular viewport.

The controller preserves the fast empty-window path while allowing QVTK/OpenGL
construction to run during otherwise idle time or concurrently with startup
file parsing.  It deliberately depends only on Qt and the lightweight lazy host;
importing this module never imports ``vtkmodules``.
"""

import os
from pathlib import Path
from typing import Callable

from PySide6 import QtCore, QtWidgets

from molecule_editor.config.constants import DEFAULT_VTK_PREWARM_POLICY, VTK_PREWARM_POLICIES
from molecule_editor.core.startup_trace import startup_mark, startup_span

_INPUT_EVENT_TYPES = {
    QtCore.QEvent.Type.KeyPress,
    QtCore.QEvent.Type.MouseButtonPress,
    QtCore.QEvent.Type.MouseButtonDblClick,
    QtCore.QEvent.Type.Wheel,
    QtCore.QEvent.Type.TouchBegin,
    QtCore.QEvent.Type.TabletPress,
    QtCore.QEvent.Type.DragEnter,
    QtCore.QEvent.Type.Drop,
}


def normalize_vtk_prewarm_policy(value: object) -> str:
    """Return a supported prewarm policy, honoring an environment override."""

    override = str(os.environ.get("MOLEVIA_VTK_PREWARM_POLICY", "") or "").strip().lower()
    candidate = override or str(value or "").strip().lower()
    aliases = {
        "off": "never",
        "none": "never",
        "startup": "startup-file-only",
        "startup_only": "startup-file-only",
        "startup-only": "startup-file-only",
        "after-show": "always-after-show",
        "always": "always-after-show",
    }
    candidate = aliases.get(candidate, candidate)
    if candidate not in VTK_PREWARM_POLICIES:
        return DEFAULT_VTK_PREWARM_POLICY
    return candidate


def default_idle_delay_msec() -> int:
    raw = str(os.environ.get("MOLEVIA_VTK_PREWARM_IDLE_MSEC", "") or "").strip()
    try:
        value = int(raw) if raw else 75
    except ValueError:
        value = 75
    return max(0, min(value, 5_000))


class VtkPrewarmController(QtCore.QObject):
    """Coordinate QVTK prewarming without importing or owning VTK directly."""

    def __init__(
        self,
        view_host: object,
        parent: QtCore.QObject | None = None,
        *,
        policy: object = DEFAULT_VTK_PREWARM_POLICY,
        idle_delay_msec: int | None = None,
    ) -> None:
        super().__init__(parent)
        self._view_host = view_host
        self._policy = normalize_vtk_prewarm_policy(policy)
        self._idle_delay_msec = default_idle_delay_msec() if idle_delay_msec is None else max(0, int(idle_delay_msec))
        self._idle_timer = QtCore.QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.timeout.connect(self._run_idle_prewarm)
        self._dialog_timer_pending = False
        self._prewarm_in_progress = False
        self._prewarmed = False
        self._hit_recorded = False
        self._shutdown = False
        self._event_filter_installed = False

        set_observer = getattr(view_host, "set_initialization_observer", None)
        if callable(set_observer):
            set_observer(self._on_host_ensure_view)

    @property
    def policy(self) -> str:
        return self._policy

    @property
    def idle_delay_msec(self) -> int:
        return self._idle_delay_msec

    @property
    def is_prewarmed(self) -> bool:
        return bool(self._prewarmed and self._is_view_initialized())

    def set_policy(self, policy: object) -> str:
        normalized = normalize_vtk_prewarm_policy(policy)
        if normalized == self._policy:
            return normalized
        self.cancel_idle(reason="policy_changed")
        self._policy = normalized
        return normalized

    def _is_view_initialized(self) -> bool:
        return bool(getattr(self._view_host, "is_initialized", False))

    def _install_event_filter(self) -> None:
        if self._event_filter_installed:
            return
        app = QtWidgets.QApplication.instance()
        if app is None:
            return
        app.installEventFilter(self)
        self._event_filter_installed = True

    def _remove_event_filter(self) -> None:
        if not self._event_filter_installed:
            return
        app = QtWidgets.QApplication.instance()
        if app is not None:
            try:
                app.removeEventFilter(self)
            except RuntimeError:
                pass
        self._event_filter_installed = False

    def schedule_after_first_show(self) -> bool:
        """Schedule policy-appropriate idle work after the first visible frame."""

        if self._shutdown or self._is_view_initialized():
            return False
        if self._policy not in {"idle", "always-after-show"}:
            return False
        delay = 0 if self._policy == "always-after-show" else self._idle_delay_msec
        self._idle_timer.start(delay)
        if self._policy == "idle":
            self._install_event_filter()
        startup_mark("qvtk_prewarm_scheduled", reason="after_first_show", policy=self._policy, delay_msec=delay)
        return True

    def schedule_for_file_dialog(self) -> bool:
        """Use the native dialog's nested event loop as otherwise user-wait time."""

        if self._shutdown or self._is_view_initialized() or self._dialog_timer_pending:
            return False
        if self._policy not in {"idle", "always-after-show"}:
            return False
        self.cancel_idle(reason="file_dialog_superseded_idle")
        self._dialog_timer_pending = True
        startup_mark("qvtk_prewarm_scheduled", reason="file_dialog", policy=self._policy, delay_msec=0)

        def invoke() -> None:
            self._dialog_timer_pending = False
            self.prewarm_now(reason="file_dialog")

        QtCore.QTimer.singleShot(0, invoke)
        return True

    def prepare_shared_imports(self, paths: list[str]) -> None:
        """Avoid racing the first NumPy import between CIF and the renderer.

        The window is already visible. Start the parser before constructing
        QVTK, as usual. Small XYZ and Gaussian inputs need no NumPy to parse.
        """
        if self._shutdown or self._policy == "never" or self._is_view_initialized():
            return
        if not paths or Path(paths[0]).suffix.lower() != ".cif":
            return
        with startup_span("file_open.shared_numpy_import"):
            try:
                import numpy  # noqa: F401
            except (ImportError, OSError) as exc:
                # Leave dependency errors to the normal file error path.
                startup_mark("file_open.shared_import_failed", exception_type=type(exc).__name__)

    def prewarm_for_startup_file(self) -> bool:
        """Synchronously prewarm after the startup parser worker has started.

        The worker can continue parsing on its QThread while the GUI thread
        constructs QVTK.  This is intentionally synchronous: a zero-delay timer
        loses the race for small files and makes the parser result wait for the
        viewport afterwards.
        """

        if self._policy == "never":
            startup_mark("qvtk_prewarm_cancelled", reason="startup_file_policy_never", policy=self._policy)
            return False
        return self.prewarm_now(reason="startup_file")

    def prewarm_now(self, *, reason: str) -> bool:
        if self._shutdown:
            startup_mark("qvtk_prewarm_cancelled", reason="shutdown", request_reason=reason, policy=self._policy)
            return False
        if self._is_view_initialized():
            self._prewarmed = True
            startup_mark("qvtk_prewarm_hit", reason=reason, policy=self._policy)
            return True
        ensure_view: Callable[[], object] | None = getattr(self._view_host, "ensure_view", None)
        if not callable(ensure_view):
            startup_mark("qvtk_prewarm_cancelled", reason="view_host_has_no_ensure", request_reason=reason, policy=self._policy)
            return False

        self.cancel_idle(reason="prewarm_started")
        self._prewarm_in_progress = True
        startup_mark("qvtk_prewarm_started", reason=reason, policy=self._policy)
        try:
            with startup_span("qvtk_prewarm", reason=reason, policy=self._policy):
                ensure_view()
            self._prewarmed = self._is_view_initialized()
            startup_mark("qvtk_prewarm_finished", reason=reason, policy=self._policy, initialized=self._prewarmed)
            return self._prewarmed
        except Exception as exc:
            startup_mark(
                "qvtk_prewarm_cancelled",
                reason="construction_failed",
                request_reason=reason,
                policy=self._policy,
                exception_type=type(exc).__name__,
            )
            return False
        finally:
            self._prewarm_in_progress = False

    def cancel_idle(self, *, reason: str) -> bool:
        try:
            active = self._idle_timer.isActive()
        except RuntimeError:
            self._remove_event_filter()
            return False
        if not active:
            self._remove_event_filter()
            return False
        self._idle_timer.stop()
        self._remove_event_filter()
        startup_mark("qvtk_prewarm_cancelled", reason=reason, policy=self._policy)
        return True

    def _run_idle_prewarm(self) -> None:
        self._remove_event_filter()
        self.prewarm_now(reason="after_first_show_idle")

    def _on_host_ensure_view(self, phase: str) -> None:
        """Record whether a real 3-D request hit or missed the prewarmed view."""

        if self._shutdown:
            return
        if phase == "reuse":
            if self._prewarmed and not self._hit_recorded:
                self._hit_recorded = True
                startup_mark("qvtk_prewarm_hit", reason="first_view_use", policy=self._policy)
            return
        if phase == "materialize" and not self._prewarm_in_progress:
            self.cancel_idle(reason="view_requested_before_idle")
            startup_mark("qvtk_prewarm_miss", reason="view_requested", policy=self._policy)

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        del watched
        if self._policy == "idle" and self._idle_timer.isActive() and event.type() in _INPUT_EVENT_TYPES:
            self.cancel_idle(reason="user_input")
        return False

    def shutdown(self) -> None:
        if self._shutdown:
            return
        self._shutdown = True
        self.cancel_idle(reason="shutdown")
        self._remove_event_filter()
        self._dialog_timer_pending = False
        set_observer = getattr(self._view_host, "set_initialization_observer", None)
        if callable(set_observer):
            set_observer(None)


__all__ = [
    "VtkPrewarmController",
    "default_idle_delay_msec",
    "normalize_vtk_prewarm_policy",
]
