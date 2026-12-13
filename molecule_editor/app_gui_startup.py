from __future__ import annotations

"""GUI startup orchestration helpers for ``molecule_editor.app``."""

from PySide6 import QtCore

from molecule_editor.app_startup import collect_startup_open_request
from molecule_editor.config.constants import CRYSTAL_COMPARISON_SUFFIX
from molecule_editor.gui.splash_screen import set_splash_message
from molecule_editor.startup_loader import build_startup_file_open_plan, schedule_startup_file_open


def select_initial_workspace_tab(win: object, paths: tuple[str, ...]) -> None:
    """Avoid constructing a saved text tab that a file would replace on open."""
    if getattr(win, "_pending_restored_tab_index", None) and any(
        not path.lower().endswith(CRYSTAL_COMPARISON_SUFFIX) for path in paths
    ):
        win._pending_restored_tab_index = None


def queue_startup_open_paths(
    win: object,
    argv: list[str],
    splash: object | None = None,
    *,
    single_shot=None,
    collect_request=collect_startup_open_request,
) -> bool:
    """Collect startup file arguments and schedule them after the window shows.

    Startup files, including files opened by OS file association/double-click,
    must not be parsed before the main window is visible.  This helper only
    builds a delayed plan and schedules ``open_paths(..., source="startup")``
    for the next Qt turn.
    """

    plan = build_startup_file_open_plan(argv, collect_request=collect_request, source="startup")
    if not plan.has_paths:
        return False
    set_splash_message(splash, "起動時ファイルを読み込みます...")
    timer = single_shot or QtCore.QTimer.singleShot
    return schedule_startup_file_open(win, plan, single_shot=timer)
