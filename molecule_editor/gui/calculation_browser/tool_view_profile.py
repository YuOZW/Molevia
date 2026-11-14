from __future__ import annotations

"""Lightweight opt-in profiling helpers for calculation-browser tool views.

The helpers are intentionally no-op unless ``MOLEVIA_UX_TRACE`` is enabled.
They keep per-update counters on the window instance so tool-view generation
cost can be attributed without changing the visible UI.
"""

from contextlib import nullcontext
from typing import Any


def tool_view_trace_enabled() -> bool:
    try:
        from molecule_editor.core.performance import ux_trace_enabled

        return bool(ux_trace_enabled())
    except Exception:
        return False


def tool_view_span(name: str, **metadata: Any):
    if not tool_view_trace_enabled():
        return nullcontext()
    try:
        from molecule_editor.core.performance import perf_span

        return perf_span(name, **metadata)
    except Exception:
        return nullcontext()


def tool_view_event(name: str, **metadata: Any) -> None:
    if not tool_view_trace_enabled():
        return
    try:
        from molecule_editor.core.performance import perf_event

        perf_event(name, **metadata)
    except Exception:
        return


def begin_tool_view_update(owner: object, *, state: str, kind: str, signature: str) -> dict[str, int]:
    counters: dict[str, int] = {
        "widget_created": 0,
        "section_created": 0,
        "button_created": 0,
        "combo_rebuild": 0,
        "combo_items": 0,
        "combo_cache_hit": 0,
        "combo_cache_miss": 0,
        "combo_populate_skipped": 0,
        "availability_cache_hit": 0,
        "availability_cache_miss": 0,
        "checkbox_created": 0,
        "spin_created": 0,
        "line_edit_created": 0,
        "signal_connect": 0,
        "signal_connect_skipped": 0,
        "state_sync_applied": 0,
        "state_sync_skipped": 0,
        "deferred_detail_scheduled": 0,
        "deferred_detail_applied": 0,
        "deferred_detail_skipped": 0,
        "deferred_detail_cancelled": 0,
        "update_requested": 0,
        "update_coalesced": 0,
        "update_flush_requested": 0,
        "update_cancelled": 0,
        "controller_dispatch": 0,
    }
    try:
        setattr(owner, "_tool_view_profile_counters", counters)
    except Exception:
        pass
    tool_view_event(
        "gui.tool_view.update.flush",
        workflow_state=state,
        tree_kind=kind,
        tool_area_signature=signature,
    )
    return counters


def end_tool_view_update(owner: object, **metadata: Any) -> None:
    counters = getattr(owner, "_tool_view_profile_counters", None)
    if not isinstance(counters, dict):
        return
    tool_view_event("gui.tool_view.update.counters", **dict(counters), **metadata)
    try:
        setattr(owner, "_tool_view_profile_counters", None)
    except Exception:
        pass


def count_tool_view(owner: object, metric: str, amount: int = 1, **metadata: Any) -> None:
    if amount <= 0:
        return
    counters = getattr(owner, "_tool_view_profile_counters", None)
    if isinstance(counters, dict):
        counters[metric] = int(counters.get(metric, 0)) + int(amount)
    if not tool_view_trace_enabled():
        return
    event_name = {
        "widget_created": "gui.tool_view.widget_created",
        "section_created": "gui.tool_view.widget_created",
        "button_created": "gui.tool_view.widget_created",
        "checkbox_created": "gui.tool_view.widget_created",
        "spin_created": "gui.tool_view.widget_created",
        "line_edit_created": "gui.tool_view.widget_created",
        "combo_rebuild": "gui.tool_view.combo_rebuild",
        "combo_cache_hit": "gui.tool_view.combo_cache_hit",
        "combo_cache_miss": "gui.tool_view.combo_cache_miss",
        "combo_populate_skipped": "gui.tool_view.combo_populate_skipped",
        "availability_cache_hit": "gui.tool_view.availability_cache_hit",
        "availability_cache_miss": "gui.tool_view.availability_cache_miss",
        "signal_connect": "gui.tool_view.signal_connect",
        "signal_connect_skipped": "gui.tool_view.signal_connect_skipped",
        "layout_freeze": "gui.tool_view.layout_freeze",
        "state_sync_applied": "gui.tool_view.state_sync.applied",
        "state_sync_skipped": "gui.tool_view.state_sync.skipped",
        "deferred_detail_scheduled": "gui.tool_view.deferred_detail.scheduled_count",
        "deferred_detail_applied": "gui.tool_view.deferred_detail.applied_count",
        "deferred_detail_skipped": "gui.tool_view.deferred_detail.skipped_count",
        "deferred_detail_cancelled": "gui.tool_view.deferred_detail.cancelled_count",
        "update_requested": "gui.tool_view.update.requested_count",
        "update_coalesced": "gui.tool_view.update.coalesced_count",
        "update_flush_requested": "gui.tool_view.update.flush_requested_count",
        "update_cancelled": "gui.tool_view.update.cancelled_count",
        "controller_dispatch": "gui.tool_view.controller.dispatch_count",
    }.get(metric, f"gui.tool_view.{metric}")
    tool_view_event(event_name, metric=metric, amount=int(amount), **metadata)
