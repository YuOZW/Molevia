from __future__ import annotations

"""Startup file-open scheduling helpers.

This module keeps double-click/command-line file opening behind a small
interface so ``molecule_editor.app`` can show the main window before any heavy
parser or VTK work starts.  The helpers intentionally avoid importing parser,
VTK, or plotting modules.
"""

from dataclasses import dataclass
from typing import Callable, Sequence

from molecule_editor.app_startup import StartupOpenRequest, collect_startup_open_request


@dataclass(frozen=True)
class StartupFileOpenPlan:
    """A delayed startup file-open operation."""

    paths: tuple[str, ...]
    source: str = "startup"
    delay_msec: int = 0
    ignored: tuple[str, ...] = ()

    @property
    def has_paths(self) -> bool:
        return bool(self.paths)


def build_startup_file_open_plan(
    argv: Sequence[str] | None,
    *,
    collect_request: Callable[[Sequence[str] | None], StartupOpenRequest] = collect_startup_open_request,
    source: str = "startup",
    delay_msec: int = 0,
) -> StartupFileOpenPlan:
    """Return the file-open plan for command-line startup paths."""

    request = collect_request(argv)
    return StartupFileOpenPlan(
        paths=tuple(str(path) for path in request.paths),
        ignored=tuple(str(value) for value in getattr(request, "ignored", ()) or ()),
        source=str(source or "startup"),
        delay_msec=max(0, int(delay_msec or 0)),
    )


def _show_startup_pending_message(window: object, plan: StartupFileOpenPlan) -> None:
    if not plan.has_paths:
        return
    try:
        status_bar = window.statusBar()  # type: ignore[attr-defined]
        status_bar.showMessage("起動時ファイルを読み込みます...", 3000)
    except Exception:
        return


def schedule_startup_file_open(
    window: object,
    plan: StartupFileOpenPlan,
    *,
    single_shot: Callable[[int, Callable[[], None]], object],
) -> bool:
    """Schedule ``window.open_paths`` after the shown window can paint.

    Returning a boolean makes the behavior easy to test without constructing a
    real QApplication.  The actual heavy loading remains in ``open_paths`` and
    therefore uses the existing asynchronous startup source policy.
    """

    if not plan.has_paths:
        return False
    paths = list(plan.paths)
    _show_startup_pending_message(window, plan)

    def _open() -> None:
        window.open_paths(paths, source=plan.source)  # type: ignore[attr-defined]

    single_shot(plan.delay_msec, _open)
    return True


__all__ = [
    "StartupFileOpenPlan",
    "build_startup_file_open_plan",
    "schedule_startup_file_open",
]
