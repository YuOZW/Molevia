from __future__ import annotations

"""Deferred file-open UI staging helpers.

The file loader result callback should make the first structure visible quickly
and then let lower-priority UI synchronization run from the Qt event loop.  This
module keeps that staging logic out of ``main_window_file_tree.py`` while still
preserving the existing MainWindow mixin hooks.
"""

from typing import Any

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.core.ux_responsiveness import (
    UxInputContext,
    current_ux_input,
    ux_input_context,
    ux_input_settled_if_no_pending,
    ux_input_state_commit,
    ux_input_visual_commit_done,
    ux_input_visual_commit_requested,
)
from molecule_editor.gui.main_window_constants import SUMMARY_ROLE


def _ensure_file_open_staging_state(window: Any) -> None:
    if not hasattr(window, "_pending_file_open_post_visible_stages"):
        window._pending_file_open_post_visible_stages = []
    if not hasattr(window, "_file_open_post_visible_stage_timer_pending"):
        window._file_open_post_visible_stage_timer_pending = False


def _active_tab(window: Any) -> int | None:
    current = getattr(getattr(window, "tabs", None), "currentIndex", None)
    return current() if callable(current) else None


def schedule_file_open_post_first_visible_stage(
    window: Any,
    file_item: QtWidgets.QTreeWidgetItem,
    file_path: str,
    *,
    update_coordinate: bool = True,
) -> None:
    """Schedule side/tool/tab updates after first structure display.

    ``file_open_async_result`` previously included root creation, first display,
    side-panel refresh, tool-area sync and tab switching in one callback.  The
    first visible structure is the latency-critical part; the rest can be staged
    onto the next event-loop turn without changing the final UI state.
    """

    _ensure_file_open_staging_state(window)
    context = current_ux_input()
    pending = window._pending_file_open_post_visible_stages
    if pending and pending[-1].get("ux_input_context") is context:
        job = pending[-1]
        job["file_item"] = file_item
        job["file_path"] = str(file_path or "")
        job["update_coordinate"] = bool(job.get("update_coordinate")) or bool(update_coordinate)
        job["coalesced_count"] = int(job.get("coalesced_count") or 1) + 1
        perf_event(
            "gui.file_actions.file_open_post_first_visible_ui.coalesced",
            path=str(file_path or ""),
            pending=len(pending),
            coalesced_count=int(job["coalesced_count"]),
        )
        with ux_input_context(context):
            ux_input_state_commit(
                surface="file_open_post_first_visible_ui_coalesced",
                stage="post_first_visible",
                path=str(file_path or ""),
                coalesced_count=int(job["coalesced_count"]),
            )
        return
    job = {
        "file_item": file_item,
        "file_path": str(file_path or ""),
        "tab_at_activation": _active_tab(window),
        "update_coordinate": bool(update_coordinate),
        "ux_input_context": context,
        "coalesced_count": 1,
    }
    pending.append(job)
    with ux_input_context(context):
        ux_input_visual_commit_requested(
            surface="file_open_post_first_visible_ui",
            stage="post_first_visible",
            path=str(file_path or ""),
        )
        ux_input_state_commit(
            surface="file_open_post_first_visible_ui_scheduled",
            stage="post_first_visible",
            path=str(file_path or ""),
        )
    perf_event(
        "gui.file_actions.file_open_post_first_visible_ui.deferred",
        path=str(file_path or ""),
        pending=len(window._pending_file_open_post_visible_stages),
    )
    if not bool(getattr(window, "_file_open_post_visible_stage_timer_pending", False)):
        window._file_open_post_visible_stage_timer_pending = True
        QtCore.QTimer.singleShot(0, lambda: run_pending_file_open_post_first_visible_stage(window))


def run_pending_file_open_post_first_visible_stage(window: Any) -> None:
    """Run one deferred post-first-visible UI stage."""

    _ensure_file_open_staging_state(window)
    window._file_open_post_visible_stage_timer_pending = False
    if not window._pending_file_open_post_visible_stages:
        return
    job = window._pending_file_open_post_visible_stages.pop(0)
    file_item = job.get("file_item")
    file_path = str(job.get("file_path") or "")
    update_coordinate = bool(job.get("update_coordinate"))
    context = job.get("ux_input_context")
    if not isinstance(context, UxInputContext):
        context = None
    with ux_input_context(context):
        with perf_span("gui.file_actions.file_open_post_first_visible_ui", path=file_path):
            if isinstance(file_item, QtWidgets.QTreeWidgetItem):
                try:
                    window._current_tree_summary = str(file_item.data(0, SUMMARY_ROLE) or "")
                except Exception:
                    pass
                request_tool_area_update = getattr(window, "_request_tool_area_update", None)
                update_tool_area = request_tool_area_update if callable(request_tool_area_update) else getattr(window, "_update_tool_area", None)
                if callable(update_tool_area):
                    with perf_span("gui.file_actions.file_open_post_first_visible_ui.update_tool_area", path=file_path):
                        if callable(request_tool_area_update):
                            update_tool_area(file_item, reason="file_open_post_first_visible")
                        else:
                            update_tool_area(file_item)
            refresh_side_texts = getattr(window, "_refresh_side_texts", None)
            if callable(refresh_side_texts):
                with perf_span("gui.file_actions.file_open_post_first_visible_ui.refresh_side_texts", path=file_path):
                    refresh_side_texts(update_coordinate=update_coordinate)
            tabs = getattr(window, "tabs", None)
            # A click after the first visible frame takes precedence over
            # the deferred default tab selection for the newly opened file.
            if tabs is not None and hasattr(tabs, "setCurrentIndex") and _active_tab(window) == job["tab_at_activation"]:
                with perf_span("gui.file_actions.file_open_post_first_visible_ui.set_3d_tab", path=file_path):
                    tabs.setCurrentIndex(0)
        perf_event("gui.file_actions.file_open_post_first_visible_ui.complete", path=file_path)
        ux_input_state_commit(
            surface="file_open_post_first_visible_ui_complete",
            stage="post_first_visible",
            path=file_path,
        )
        ux_input_visual_commit_done(
            surface="file_open_post_first_visible_ui",
            stage="post_first_visible",
            path=file_path,
        )
        ux_input_settled_if_no_pending(
            context,
            surface="file_open_post_first_visible_ui_complete",
            stage="post_first_visible",
            path=file_path,
        )
    if window._pending_file_open_post_visible_stages:
        window._file_open_post_visible_stage_timer_pending = True
        QtCore.QTimer.singleShot(0, lambda: run_pending_file_open_post_first_visible_stage(window))


def drain_file_open_post_first_visible_stages_for_tests(window: Any) -> None:
    """Synchronously drain deferred post-first-visible stages in tests."""

    _ensure_file_open_staging_state(window)
    guard = 0
    while window._pending_file_open_post_visible_stages and guard < 1000:
        guard += 1
        window._file_open_post_visible_stage_timer_pending = False
        run_pending_file_open_post_first_visible_stage(window)
    if window._pending_file_open_post_visible_stages:
        raise RuntimeError("file open post-first-visible staging did not drain")
