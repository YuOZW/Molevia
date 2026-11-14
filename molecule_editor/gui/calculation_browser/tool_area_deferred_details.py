from __future__ import annotations

"""Idle completion helpers for non-critical tool-view details.

Tool sections stay expanded and visible.  Only expensive or non-essential text
work such as tooltip/status-tip/detail-label population is deferred to the next
Qt event-loop turn so the section/control skeleton can be built first.
"""

from collections.abc import Callable
from typing import Any

from PySide6 import QtCore, QtWidgets

_PLACEHOLDER = "…"


def _count(owner: object | None, metric: str, **metadata: Any) -> None:
    if owner is None:
        return
    try:
        counter = getattr(owner, "_tool_view_count", None)
        if callable(counter):
            counter(metric, **metadata)
    except Exception:
        return


def _event(owner: object | None, name: str, **metadata: Any) -> None:
    if owner is None:
        return
    try:
        event = getattr(owner, "_tool_view_event", None)
        if callable(event):
            event(name, **metadata)
    except Exception:
        return


def _next_generation(owner: object | None) -> int:
    if owner is None:
        return 0
    generation = int(getattr(owner, "_tool_view_deferred_detail_generation", 0) or 0) + 1
    try:
        setattr(owner, "_tool_view_deferred_detail_generation", generation)
    except Exception:
        pass
    return generation


def current_deferred_detail_generation(owner: object | None) -> int:
    try:
        return int(getattr(owner, "_tool_view_deferred_detail_generation", 0) or 0)
    except Exception:
        return 0


def begin_deferred_detail_batch(owner: object | None, *, workflow_state: str = "", tree_kind: str = "") -> int:
    """Start a new batch and invalidate callbacks from previous tool-view builds."""

    generation = _next_generation(owner)
    _event(
        owner,
        "gui.tool_view.deferred_detail.batch_start",
        generation=generation,
        workflow_state=workflow_state,
        tree_kind=tree_kind,
    )
    return generation


def end_deferred_detail_batch(owner: object | None, *, generation: int | None = None, workflow_state: str = "", tree_kind: str = "") -> None:
    _event(
        owner,
        "gui.tool_view.deferred_detail.batch_end",
        generation=current_deferred_detail_generation(owner) if generation is None else int(generation),
        workflow_state=workflow_state,
        tree_kind=tree_kind,
    )


def schedule_deferred_widget_detail(
    owner: object | None,
    widget: QtWidgets.QWidget | None,
    *,
    target: str,
    value: str | Callable[[], str],
    generation: int | None = None,
    placeholder: str | None = None,
    detail_key: str = "",
) -> None:
    """Apply a widget detail on the next event-loop turn.

    ``target`` may be ``tooltip``, ``status_tip``, ``accessible_description`` or
    ``text``.  Stale callbacks are skipped when a newer tool-view update has
    started before the idle callback runs.
    """

    if widget is None:
        return
    if generation is None:
        generation = current_deferred_detail_generation(owner)
    target = str(target)
    detail_key = str(detail_key or target)
    if placeholder is not None and target == "text" and hasattr(widget, "setText"):
        try:
            widget.setText(str(placeholder))  # type: ignore[attr-defined]
        except RuntimeError:
            return
    _count(owner, "deferred_detail_scheduled", target=target, detail_key=detail_key)
    _event(owner, "gui.tool_view.deferred_detail.scheduled", target=target, detail_key=detail_key, generation=int(generation))

    def apply_detail() -> None:
        try:
            if current_deferred_detail_generation(owner) != int(generation):
                _count(owner, "deferred_detail_cancelled", target=target, detail_key=detail_key)
                _event(owner, "gui.tool_view.deferred_detail.cancelled", target=target, detail_key=detail_key, generation=int(generation))
                return
            text = value() if callable(value) else value
            text = str(text)
            if target == "tooltip":
                if widget.toolTip() == text:
                    _count(owner, "deferred_detail_skipped", target=target, detail_key=detail_key)
                    return
                widget.setToolTip(text)
            elif target == "status_tip":
                if widget.statusTip() == text:
                    _count(owner, "deferred_detail_skipped", target=target, detail_key=detail_key)
                    return
                widget.setStatusTip(text)
            elif target == "accessible_description":
                if widget.accessibleDescription() == text:
                    _count(owner, "deferred_detail_skipped", target=target, detail_key=detail_key)
                    return
                widget.setAccessibleDescription(text)
            elif target == "text" and hasattr(widget, "setText"):
                current = widget.text() if hasattr(widget, "text") else ""  # type: ignore[attr-defined]
                if str(current) == text:
                    _count(owner, "deferred_detail_skipped", target=target, detail_key=detail_key)
                    return
                widget.setText(text)  # type: ignore[attr-defined]
            else:
                _count(owner, "deferred_detail_skipped", target=target, detail_key=detail_key, reason="unsupported_target")
                return
            _count(owner, "deferred_detail_applied", target=target, detail_key=detail_key)
            _event(owner, "gui.tool_view.deferred_detail.applied", target=target, detail_key=detail_key, generation=int(generation))
        except RuntimeError:
            _count(owner, "deferred_detail_cancelled", target=target, detail_key=detail_key, reason="deleted_widget")

    QtCore.QTimer.singleShot(0, apply_detail)


def deferred_tool_label(
    owner: object | None,
    text: str | Callable[[], str],
    *,
    placeholder: str = _PLACEHOLDER,
    bold: bool = False,
    generation: int | None = None,
    detail_key: str = "label",
) -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(str(placeholder))
    label.setWordWrap(True)
    if bold:
        font = label.font()
        font.setBold(True)
        label.setFont(font)
    schedule_deferred_widget_detail(
        owner,
        label,
        target="text",
        value=text,
        generation=generation,
        detail_key=detail_key,
    )
    return label
