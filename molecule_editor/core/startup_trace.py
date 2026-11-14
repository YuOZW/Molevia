from __future__ import annotations

"""Lightweight in-process trace used by ``tools/profile_startup.py``.

The recorder is opt-in through ``MOLEVIA_STARTUP_TRACE``. Normal application
runs keep the module disabled; calls then return immediately and do not create
trace events. Startup profiling enables it before importing Molevia so GUI
construction and background file-loader work share one process-relative clock.

Since beta 1.2.28 every span receives a stable ``span_id`` and
``parent_span_id``. Snapshot generation annotates each span with inclusive,
direct-child-union, and exclusive durations. ``duration_seconds`` and the
legacy ``total_seconds`` summary remain inclusive for backward compatibility.
"""

import itertools
import os
import threading
import time
from typing import Any, Mapping, Sequence

_TRUTHY = {"1", "true", "yes", "on", "enable", "enabled"}
_ENABLED = str(os.environ.get("MOLEVIA_STARTUP_TRACE", "") or "").strip().lower() in _TRUTHY
try:
    _T0 = float(os.environ.get("MOLEVIA_STARTUP_TRACE_T0", "")) if _ENABLED else 0.0
except (TypeError, ValueError):
    _T0 = 0.0
if _ENABLED and _T0 <= 0.0:
    _T0 = time.perf_counter()

_LOCK = threading.Lock()
_EVENTS: list[dict[str, Any]] = []
_LOCAL = threading.local()
_SPAN_IDS = itertools.count(1)


class _StackEntry:
    __slots__ = ("name", "span_id")

    def __init__(self, name: str, span_id: str) -> None:
        self.name = name
        self.span_id = span_id


def startup_trace_enabled() -> bool:
    return bool(_ENABLED)


def startup_timer() -> float:
    """Return a timer token, or ``0.0`` when startup tracing is disabled."""

    return time.perf_counter() if _ENABLED else 0.0


def _safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_safe(item) for item in value]
    try:
        return str(value)
    except Exception:
        return f"<{type(value).__name__}>"


def _stack() -> list[_StackEntry]:
    stack = getattr(_LOCAL, "stack", None)
    if stack is None:
        stack = []
        _LOCAL.stack = stack
    return stack


def _new_span_id() -> str:
    return f"{threading.get_ident()}:{next(_SPAN_IDS)}"


def _parent_fields(stack: Sequence[_StackEntry]) -> tuple[str, str]:
    if not stack:
        return "", ""
    parent = stack[-1]
    return parent.name, parent.span_id


def startup_mark(name: str, **metadata: Any) -> None:
    if not _ENABLED:
        return
    now = time.perf_counter()
    stack = _stack()
    parent, parent_span_id = _parent_fields(stack)
    event = {
        "kind": "milestone",
        "name": str(name),
        "time_seconds": now - _T0,
        "thread_id": int(threading.get_ident()),
        "thread_name": threading.current_thread().name,
        "depth": len(stack),
        "parent": parent,
        "parent_span_id": parent_span_id,
        "metadata": _safe(metadata),
    }
    with _LOCK:
        _EVENTS.append(event)


def startup_duration(name: str, started: float, **metadata: Any) -> None:
    if not _ENABLED or not started:
        return
    ended = time.perf_counter()
    stack = _stack()
    parent, parent_span_id = _parent_fields(stack)
    event = {
        "kind": "span",
        "name": str(name),
        "span_id": _new_span_id(),
        "parent_span_id": parent_span_id,
        "start_seconds": float(started - _T0),
        "end_seconds": float(ended - _T0),
        "duration_seconds": float(ended - started),
        "thread_id": int(threading.get_ident()),
        "thread_name": threading.current_thread().name,
        "depth": len(stack),
        "parent": parent,
        "metadata": _safe(metadata),
    }
    with _LOCK:
        _EVENTS.append(event)


class _NullSpan:
    __slots__ = ()

    def __enter__(self) -> "_NullSpan":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        return False


_NULL_SPAN = _NullSpan()


class _StartupSpan:
    __slots__ = ("name", "metadata", "started", "stack", "span_id")

    def __init__(self, name: str, metadata: Mapping[str, Any]) -> None:
        self.name = str(name)
        self.metadata = dict(metadata)
        self.started = 0.0
        self.stack: list[_StackEntry] | None = None
        self.span_id = ""

    def __enter__(self) -> "_StartupSpan":
        self.started = time.perf_counter()
        self.span_id = _new_span_id()
        self.stack = _stack()
        self.stack.append(_StackEntry(self.name, self.span_id))
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        ended = time.perf_counter()
        stack = self.stack or _stack()
        if stack and stack[-1].span_id == self.span_id:
            stack.pop()
        event_metadata = dict(self.metadata)
        if exc_type is not None:
            event_metadata["exception_type"] = getattr(exc_type, "__name__", str(exc_type))
        parent, parent_span_id = _parent_fields(stack)
        event = {
            "kind": "span",
            "name": self.name,
            "span_id": self.span_id,
            "parent_span_id": parent_span_id,
            "start_seconds": float(self.started - _T0),
            "end_seconds": float(ended - _T0),
            "duration_seconds": float(ended - self.started),
            "thread_id": int(threading.get_ident()),
            "thread_name": threading.current_thread().name,
            "depth": len(stack),
            "parent": parent,
            "metadata": _safe(event_metadata),
        }
        with _LOCK:
            _EVENTS.append(event)
        return False


def startup_span(name: str, **metadata: Any) -> _StartupSpan | _NullSpan:
    if not _ENABLED:
        return _NULL_SPAN
    return _StartupSpan(name, metadata)


def startup_traced(name: str):  # noqa: ANN201
    """Decorate a function with a startup span without wrapping normal runs."""

    def decorate(callback):  # noqa: ANN001, ANN202
        if not _ENABLED:
            return callback

        def wrapped(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
            with startup_span(name):
                return callback(*args, **kwargs)

        wrapped.__name__ = getattr(callback, "__name__", "wrapped")
        wrapped.__doc__ = getattr(callback, "__doc__", None)
        wrapped.__module__ = getattr(callback, "__module__", None)
        return wrapped

    return decorate


def startup_call(name: str, callback, **metadata: Any):  # noqa: ANN001, ANN201
    """Call a zero-argument callback inside a startup span."""

    with startup_span(name, **metadata):
        return callback()


def _float(value: object) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed


def _merged_interval_length(intervals: Sequence[tuple[float, float]]) -> float:
    clean = sorted((float(start), float(end)) for start, end in intervals if end >= start)
    if not clean:
        return 0.0
    total = 0.0
    current_start, current_end = clean[0]
    for start, end in clean[1:]:
        if start <= current_end:
            current_end = max(current_end, end)
        else:
            total += current_end - current_start
            current_start, current_end = start, end
    return total + current_end - current_start


def annotate_startup_span_timings(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Return copied events annotated with inclusive/child-union/exclusive time.

    Explicit ``parent_span_id`` links are preferred. Timer-style spans created
    with :func:`startup_duration` cannot push a context while the measured code
    executes, so their timing parent is inferred as the narrowest same-thread
    span that fully contains them. This preserves the existing low-overhead
    timer API while producing a usable interval tree. Child intervals are
    clipped to the parent and unioned, so overlaps are never double-counted.
    """

    annotated = [dict(event) for event in events]
    span_indices = [index for index, event in enumerate(annotated) if event.get("kind") == "span"]
    span_ids: dict[int, str] = {}
    index_by_span_id: dict[str, int] = {}
    intervals: dict[int, tuple[float, float]] = {}
    for index in span_indices:
        event = annotated[index]
        span_id = str(event.get("span_id") or f"legacy:{index}")
        span_ids[index] = span_id
        index_by_span_id[span_id] = index
        start = _float(event.get("start_seconds"))
        end = _float(event.get("end_seconds"))
        duration = _float(event.get("duration_seconds"))
        if start is None or end is None:
            inclusive = max(0.0, duration or 0.0)
            start = 0.0
            end = inclusive
        intervals[index] = (start, end)

    effective_parent: dict[int, int | None] = {}
    for index in span_indices:
        event = annotated[index]
        explicit_parent_id = str(event.get("parent_span_id") or "")
        explicit_parent_index = index_by_span_id.get(explicit_parent_id)
        inferred = False
        parent_index = explicit_parent_index
        if parent_index is None:
            start, end = intervals[index]
            duration = max(0.0, end - start)
            candidates: list[tuple[float, float, int]] = []
            for candidate_index in span_indices:
                if candidate_index == index:
                    continue
                candidate = annotated[candidate_index]
                if candidate.get("thread_id") != event.get("thread_id"):
                    continue
                candidate_start, candidate_end = intervals[candidate_index]
                candidate_duration = max(0.0, candidate_end - candidate_start)
                strictly_contains = (
                    candidate_start <= start
                    and candidate_end >= end
                    and candidate_duration > duration + 1e-12
                )
                if strictly_contains:
                    candidates.append((candidate_duration, -candidate_start, candidate_index))
            if candidates:
                parent_index = min(candidates)[2]
                inferred = True
        effective_parent[index] = parent_index
        if parent_index is not None:
            parent_event = annotated[parent_index]
            event["timing_parent_span_id"] = span_ids[parent_index]
            event["timing_parent"] = str(parent_event.get("name") or "")
            event["timing_parent_inferred"] = bool(inferred)
        else:
            event["timing_parent_span_id"] = ""
            event["timing_parent"] = ""
            event["timing_parent_inferred"] = False

    children_by_parent: dict[int, list[int]] = {}
    for child_index, parent_index in effective_parent.items():
        if parent_index is not None:
            children_by_parent.setdefault(parent_index, []).append(child_index)

    for index in span_indices:
        event = annotated[index]
        start, end = intervals[index]
        inclusive = max(0.0, end - start)
        child_intervals: list[tuple[float, float]] = []
        for child_index in children_by_parent.get(index, []):
            child_start, child_end = intervals[child_index]
            clipped_start = max(start, child_start)
            clipped_end = min(end, child_end)
            if clipped_end >= clipped_start:
                child_intervals.append((clipped_start, clipped_end))
        child_union = min(inclusive, _merged_interval_length(child_intervals))
        exclusive = max(0.0, inclusive - child_union)
        event["duration_seconds"] = inclusive
        event["inclusive_seconds"] = inclusive
        event["child_union_seconds"] = child_union
        event["exclusive_seconds"] = exclusive
    return annotated


def summarize_startup_spans(events: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    summary: dict[str, dict[str, Any]] = {}
    for event in events:
        if event.get("kind") != "span":
            continue
        name = str(event.get("name") or "")
        inclusive = _float(event.get("inclusive_seconds"))
        if inclusive is None:
            inclusive = max(0.0, _float(event.get("duration_seconds")) or 0.0)
        child_union = max(0.0, _float(event.get("child_union_seconds")) or 0.0)
        exclusive = _float(event.get("exclusive_seconds"))
        if exclusive is None:
            exclusive = max(0.0, inclusive - child_union)
        item = summary.setdefault(
            name,
            {
                "count": 0,
                "total_seconds": 0.0,
                "max_seconds": 0.0,
                "inclusive_total_seconds": 0.0,
                "inclusive_max_seconds": 0.0,
                "child_union_total_seconds": 0.0,
                "child_union_max_seconds": 0.0,
                "exclusive_total_seconds": 0.0,
                "exclusive_max_seconds": 0.0,
                "threads": [],
            },
        )
        item["count"] += 1
        item["total_seconds"] += inclusive
        item["max_seconds"] = max(float(item["max_seconds"]), inclusive)
        item["inclusive_total_seconds"] += inclusive
        item["inclusive_max_seconds"] = max(float(item["inclusive_max_seconds"]), inclusive)
        item["child_union_total_seconds"] += child_union
        item["child_union_max_seconds"] = max(float(item["child_union_max_seconds"]), child_union)
        item["exclusive_total_seconds"] += exclusive
        item["exclusive_max_seconds"] = max(float(item["exclusive_max_seconds"]), exclusive)
        thread_name = str(event.get("thread_name") or "")
        if thread_name and thread_name not in item["threads"]:
            item["threads"].append(thread_name)
    return summary


def startup_trace_snapshot() -> dict[str, Any]:
    with _LOCK:
        raw_events = [dict(event) for event in _EVENTS]
    events = annotate_startup_span_timings(raw_events)
    return {
        "enabled": bool(_ENABLED),
        "clock": "time.perf_counter",
        "timing_model": "inclusive_child_union_exclusive_v1",
        "event_count": len(events),
        "events": events,
        "span_summary": summarize_startup_spans(events),
    }
