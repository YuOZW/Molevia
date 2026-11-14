from __future__ import annotations

"""Coalesce calculation-browser tool-view update requests.

The public ``_update_tool_area`` method remains an immediate compatibility API.
Callers that may emit several updates in one Qt turn should use the request
path so only the latest item is rendered and synced.
"""

from typing import Any

from PySide6 import QtCore, QtWidgets

from molecule_editor.gui.calculation_browser.tool_view_profile import count_tool_view, tool_view_event


_PENDING_ITEM_ATTR = "_tool_area_update_pending_item"
_PENDING_REASONS_ATTR = "_tool_area_update_pending_reasons"
_PENDING_SCHEDULED_ATTR = "_tool_area_update_pending_scheduled"
_PENDING_COUNT_ATTR = "_tool_area_update_pending_count"


def _safe_current_item(owner: object) -> Any:
    tree = getattr(owner, "tree", None)
    if tree is None:
        return None
    try:
        return tree.currentItem()
    except Exception:
        return None


def request_tool_area_update(owner: object, item: Any = None, *, reason: str = "") -> None:
    """Schedule a coalesced tool area update for the next event-loop turn."""

    if item is None:
        item = _safe_current_item(owner)
    reasons = getattr(owner, _PENDING_REASONS_ATTR, None)
    if not isinstance(reasons, list):
        reasons = []
        setattr(owner, _PENDING_REASONS_ATTR, reasons)
    reason_text = str(reason or "unspecified")
    if reason_text and reason_text not in reasons:
        reasons.append(reason_text)
    setattr(owner, _PENDING_ITEM_ATTR, item)
    count = int(getattr(owner, _PENDING_COUNT_ATTR, 0) or 0) + 1
    setattr(owner, _PENDING_COUNT_ATTR, count)

    scheduled = bool(getattr(owner, _PENDING_SCHEDULED_ATTR, False))
    if scheduled:
        count_tool_view(owner, "update_coalesced", 1, reason=reason_text, pending_count=count)
        tool_view_event(
            "gui.tool_view.update.coalesced",
            reason=reason_text,
            pending_count=count,
            merged_reasons=",".join(reasons),
        )
        return

    setattr(owner, _PENDING_SCHEDULED_ATTR, True)
    count_tool_view(owner, "update_requested", 1, reason=reason_text, pending_count=count)
    tool_view_event(
        "gui.tool_view.update.request_queued",
        reason=reason_text,
        pending_count=count,
        merged_reasons=",".join(reasons),
    )

    def flush_later() -> None:
        flush_requested_tool_area_update(owner)

    QtCore.QTimer.singleShot(0, flush_later)


def flush_requested_tool_area_update(owner: object) -> bool:
    """Flush a pending coalesced update if one exists.

    Returns True when an update was dispatched.
    """

    if not bool(getattr(owner, _PENDING_SCHEDULED_ATTR, False)) and not hasattr(owner, _PENDING_ITEM_ATTR):
        return False
    item = getattr(owner, _PENDING_ITEM_ATTR, None)
    reasons = getattr(owner, _PENDING_REASONS_ATTR, None)
    if not isinstance(reasons, list):
        reasons = []
    pending_count = int(getattr(owner, _PENDING_COUNT_ATTR, 0) or 0)
    setattr(owner, _PENDING_SCHEDULED_ATTR, False)
    setattr(owner, _PENDING_ITEM_ATTR, None)
    setattr(owner, _PENDING_REASONS_ATTR, [])
    setattr(owner, _PENDING_COUNT_ATTR, 0)

    count_tool_view(owner, "update_flush_requested", 1, pending_count=pending_count)
    tool_view_event(
        "gui.tool_view.update.flush_requested",
        pending_count=pending_count,
        merged_reasons=",".join(str(r) for r in reasons),
    )
    update = getattr(owner, "_update_tool_area", None)
    if not callable(update):
        return False
    try:
        update(item)
    except RuntimeError:
        return False
    return True


def cancel_requested_tool_area_update(owner: object, *, reason: str = "") -> None:
    pending_count = int(getattr(owner, _PENDING_COUNT_ATTR, 0) or 0)
    setattr(owner, _PENDING_SCHEDULED_ATTR, False)
    setattr(owner, _PENDING_ITEM_ATTR, None)
    setattr(owner, _PENDING_REASONS_ATTR, [])
    setattr(owner, _PENDING_COUNT_ATTR, 0)
    if pending_count:
        count_tool_view(owner, "update_cancelled", 1, reason=str(reason or ""), pending_count=pending_count)
        tool_view_event("gui.tool_view.update.cancelled", reason=str(reason or ""), pending_count=pending_count)
