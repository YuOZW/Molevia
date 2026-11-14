from __future__ import annotations

"""Stable signal connection helpers for the calculation-browser tool view.

The tool area uses persistent pages and controls.  Signal wiring must therefore
be idempotent: restoring an existing page should not add another lambda/slot to
an already-connected widget.  This module keeps the connection marker on the
widget itself and reports both real connections and skipped duplicate attempts
through the existing tool-view profiler.
"""

from typing import Any, Callable

from PySide6 import QtWidgets


def _connection_set(widget: QtWidgets.QWidget) -> set[str]:
    keys = getattr(widget, "_molevia_tool_view_signal_keys", None)
    if not isinstance(keys, set):
        keys = set()
        try:
            setattr(widget, "_molevia_tool_view_signal_keys", keys)
        except Exception:
            return set()
    return keys


def connect_tool_signal_once(
    owner: object,
    widget: QtWidgets.QWidget,
    signal_name: str,
    signal: Any,
    slot: Callable[..., Any],
    *,
    key: str | None = None,
    widget_type: str | None = None,
    **metadata: Any,
) -> bool:
    """Connect ``signal`` to ``slot`` once for ``widget``.

    Returns True when a new Qt connection was made.  Returns False when an
    equivalent connection was already present and skipped.
    """

    object_name = ""
    try:
        object_name = str(widget.objectName() or "")
    except Exception:
        object_name = ""
    stable_key = str(key or f"{object_name}:{signal_name}:{getattr(slot, '__name__', repr(slot))}")
    keys = _connection_set(widget)
    count = getattr(owner, "_tool_view_count", None)
    count_metadata = {
        "signal": signal_name,
        "widget_type": widget_type or type(widget).__name__,
        "object_name": object_name,
        "stable_key": stable_key,
        **metadata,
    }
    if stable_key in keys:
        if callable(count):
            count("signal_connect_skipped", **count_metadata)
        return False
    signal.connect(slot)
    keys.add(stable_key)
    if callable(count):
        count("signal_connect", **count_metadata)
    return True


def set_tool_callback(widget: QtWidgets.QWidget, callback: Callable[..., Any] | None, **metadata: Any) -> None:
    """Store the current action callback/metadata on a reusable tool widget."""

    try:
        setattr(widget, "_molevia_tool_callback", callback)
    except Exception:
        pass
    for key, value in metadata.items():
        try:
            setattr(widget, f"_molevia_tool_{key}", value)
        except Exception:
            pass
        try:
            widget.setProperty(f"molevia_{key}", value)
        except Exception:
            pass


def invoke_stored_tool_button_callback(owner: object, widget: QtWidgets.QWidget, _checked: bool = False) -> None:
    """Invoke a stored workflow/tool button callback without relying on QObject.sender()."""

    callback = getattr(widget, "_molevia_tool_callback", None)
    if callback is None:
        return
    action_name = str(getattr(widget, "_molevia_tool_action_name", "") or getattr(widget, "text", lambda: "")() or "tool_button")
    modal = bool(getattr(widget, "_molevia_tool_modal_launch_candidate", False))
    invoker = getattr(owner, "_invoke_workflow_tool_button_callback", None)
    if callable(invoker):
        invoker(callback, action_name=action_name, modal_launch_candidate=modal)
    else:
        callback()
