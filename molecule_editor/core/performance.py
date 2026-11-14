from __future__ import annotations

"""Optional runtime performance tracing for UX-sensitive workflows.

The tracer is deliberately opt-in and lightweight.  It is enabled only when
``MOLEVIA_PERF_TRACE`` is set to a truthy value.  When enabled, each session
writes three files that can be attached to issue reports or handed back to
ChatGPT/Codex for bottleneck analysis:

* ``events.jsonl``: lossless event stream, one JSON object per line.
* ``events.csv``: spreadsheet-friendly event stream.
* ``summary.json``: aggregate counts and duration statistics per span name.
"""

import atexit
import csv
from contextlib import contextmanager
from functools import wraps
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import threading
import time
from typing import Any, Dict, Iterator, Mapping, Optional


_TRUTHY = {"1", "true", "yes", "on", "enable", "enabled", "trace", "perf"}
_FALSEY = {"", "0", "false", "no", "off", "disable", "disabled"}
_GLOBAL_TRACE: "PerformanceTrace | None" = None
_GLOBAL_LOCK = threading.Lock()
_OPERATION_COUNTER = 0
_OPERATION_COUNTER_LOCK = threading.Lock()
_OPERATION_LOCAL = threading.local()


@dataclass(frozen=True)
class UxOperationContext:
    id: str
    name: str
    parent_id: str
    parent_name: str
    depth: int
    metadata: Mapping[str, Any]


def _operation_stack() -> list[UxOperationContext]:
    stack = getattr(_OPERATION_LOCAL, "stack", None)
    if stack is None:
        stack = []
        _OPERATION_LOCAL.stack = stack
    return stack


def _next_operation_id(name: str) -> str:
    global _OPERATION_COUNTER
    normalized = "".join(ch if ch.isalnum() else "_" for ch in str(name).lower()).strip("_") or "operation"
    with _OPERATION_COUNTER_LOCK:
        _OPERATION_COUNTER += 1
        seq = _OPERATION_COUNTER
    return f"op{seq:06d}_{normalized[:48]}"


def current_ux_operation() -> UxOperationContext | None:
    stack = getattr(_OPERATION_LOCAL, "stack", None)
    if not stack:
        return None
    return stack[-1]


def current_ux_operation_metadata() -> Dict[str, Any]:
    stack = getattr(_OPERATION_LOCAL, "stack", None)
    if not stack:
        return {}
    current = stack[-1]
    root = stack[0]
    return {
        "operation_id": current.id,
        "operation_name": current.name,
        "operation_parent_id": current.parent_id,
        "operation_parent_name": current.parent_name,
        "operation_root_id": root.id,
        "operation_root_name": root.name,
        "operation_depth": current.depth,
        "operation_stack": [op.name for op in stack],
    }


def _merge_operation_metadata(metadata: Mapping[str, Any] | None) -> Dict[str, Any]:
    merged = dict(metadata or {})
    for key, value in current_ux_operation_metadata().items():
        merged.setdefault(key, value)
    try:
        from molecule_editor.core.ux_responsiveness import current_ux_input_metadata

        for key, value in current_ux_input_metadata().items():
            merged.setdefault(key, value)
    except Exception:
        pass
    return merged


def _semantic_operation_for_span(name: str) -> str:
    span = str(name)
    lowered = span.lower()
    exact = {
        "gui.file_actions.open_paths": "open_file",
        "gui.file_actions.on_file_loaded_async": "open_file_async_result",
        "gui.file_actions.display_molecule_from_tree": "tree_navigation",
        "gui.molecule_view.refresh_crystal_overlay": "crystal_overlay_update",
        "gui.molecule_view.build_crystal_overlays": "crystal_overlay_update",
        "gui.molecule_view.refresh_style": "visual_style_change",
        "gui.molecule_view.refresh_colors": "visual_style_change",
        "gui.molecule_view.refresh_labels_only": "visual_style_change",
        "gui.molecule_view.refresh_orbital": "mo_view",
        "gui.live_edit.preview_apply": "live_edit",
        "gui.live_edit.preview_flush": "live_edit",
    }
    if span in exact:
        return exact[span]
    if span.startswith("gui.file_actions.display."):
        return "tree_navigation"
    if span.startswith("gui.molecule_view.build_crystal_overlay_category"):
        return "crystal_overlay_update"
    if "cube" in lowered or "volume" in lowered:
        return "volume_view"
    if "mo_display" in lowered or "orbital" in lowered:
        return "mo_view"
    return ""


class _UxOperation:
    def __init__(
        self,
        name: str,
        metadata: Mapping[str, Any] | None = None,
        *,
        auto: bool = False,
        record_events: bool = True,
    ) -> None:
        self.name = str(name or "operation")
        self.metadata = dict(metadata or {})
        self.auto = bool(auto)
        self.record_events = bool(record_events)
        self.context: UxOperationContext | None = None
        self._start = 0.0

    def __enter__(self) -> UxOperationContext:
        stack = _operation_stack()
        parent = stack[-1] if stack else None
        context = UxOperationContext(
            id=_next_operation_id(self.name),
            name=self.name,
            parent_id=parent.id if parent is not None else "",
            parent_name=parent.name if parent is not None else "",
            depth=len(stack),
            metadata=_json_safe(self.metadata),
        )
        stack.append(context)
        self.context = context
        self._start = time.perf_counter()
        trace = get_perf_trace()
        if trace is not None and self.record_events:
            trace.event(
                "ux.operation.start",
                operation_id=context.id,
                operation_name=context.name,
                operation_parent_id=context.parent_id,
                operation_parent_name=context.parent_name,
                operation_depth=context.depth,
                operation_auto=self.auto,
                operation_metadata=context.metadata,
            )
        return context

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        context = self.context
        duration_ms = (time.perf_counter() - self._start) * 1000.0 if self._start else 0.0
        trace = get_perf_trace()
        if context is not None and trace is not None and self.record_events:
            event_metadata: Dict[str, Any] = {
                "operation_id": context.id,
                "operation_name": context.name,
                "operation_parent_id": context.parent_id,
                "operation_parent_name": context.parent_name,
                "operation_depth": context.depth,
                "operation_auto": self.auto,
                "operation_duration_ms": duration_ms,
                "operation_metadata": context.metadata,
            }
            if exc_type is not None:
                event_metadata["exception_type"] = getattr(exc_type, "__name__", str(exc_type))
            trace.event("ux.operation.end", **event_metadata)
        stack = _operation_stack()
        if context is not None:
            if stack and stack[-1] is context:
                stack.pop()
            elif context in stack:
                stack.remove(context)
        return False


def ux_operation(name: str, **metadata: Any) -> _UxOperation:
    record_events = bool(metadata.pop("_record_events", True))
    return _UxOperation(name, metadata, auto=False, record_events=record_events)


def _auto_ux_operation_for_span(name: str) -> _UxOperation | None:
    operation_name = _semantic_operation_for_span(name)
    if not operation_name:
        return None
    current = current_ux_operation()
    if current is not None and current.name == operation_name:
        return None
    return _UxOperation(operation_name, {"source_span": str(name)}, auto=True)


def _truthy_env(name: str) -> bool:
    value = str(os.environ.get(name, "") or "").strip().lower()
    if value in _FALSEY:
        return False
    if value in _TRUTHY:
        return True
    return bool(value)


def _env_enabled() -> bool:
    return _truthy_env("MOLEVIA_PERF_TRACE") or _truthy_env("MOLEVIA_UX_TRACE")


def _ux_env_enabled() -> bool:
    return _truthy_env("MOLEVIA_UX_TRACE")


def _float_env(name: str, default: float) -> float:
    value = str(os.environ.get(name, "") or "").strip()
    if not value:
        return float(default)
    try:
        return float(value)
    except ValueError:
        return float(default)


def slow_span_threshold_ms() -> float:
    default = 50.0 if _ux_env_enabled() else 0.0
    return max(0.0, _float_env("MOLEVIA_PERF_SLOW_SPAN_MS", default))


def ux_event_threshold_ms() -> float:
    return max(0.0, _float_env("MOLEVIA_UX_EVENT_SLOW_MS", 50.0))


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    try:
        return str(value)
    except Exception:
        return f"<{type(value).__name__}>"


def _session_root() -> Path:
    root = str(os.environ.get("MOLEVIA_PERF_TRACE_DIR", "") or "").strip()
    base = Path(root).expanduser() if root else Path.cwd() / "molevia_perf_traces"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return base / f"session_{timestamp}_pid{os.getpid()}"


@dataclass
class PerfPaths:
    root: Path
    events_jsonl: Path
    events_csv: Path
    summary_json: Path
    metadata_json: Path
    slow_events_jsonl: Path
    slow_events_csv: Path
    responsiveness_events_jsonl: Path
    responsiveness_summary_csv: Path
    responsiveness_summary_json: Path

    def as_dict(self) -> Dict[str, str]:
        return {
            "root": str(self.root),
            "events_jsonl": str(self.events_jsonl),
            "events_csv": str(self.events_csv),
            "summary_json": str(self.summary_json),
            "metadata_json": str(self.metadata_json),
            "slow_events_jsonl": str(self.slow_events_jsonl),
            "slow_events_csv": str(self.slow_events_csv),
            "responsiveness_events_jsonl": str(self.responsiveness_events_jsonl),
            "responsiveness_summary_csv": str(self.responsiveness_summary_csv),
            "responsiveness_summary_json": str(self.responsiveness_summary_json),
        }


class PerformanceTrace:
    """Thread-safe writer for optional Molevia performance traces."""

    schema_version = 1

    def __init__(self, root: Path | None = None) -> None:
        self.paths = self._prepare_paths(root or _session_root())
        self._lock = threading.RLock()
        self._event_count = 0
        self._aggregates: Dict[str, Dict[str, float]] = {}
        self._slow_event_count = 0
        self._closed = False
        self._jsonl = self.paths.events_jsonl.open("a", encoding="utf-8")
        self._csv_file = self.paths.events_csv.open("a", encoding="utf-8", newline="")
        self._csv = csv.DictWriter(
            self._csv_file,
            fieldnames=[
                "index",
                "timestamp_iso",
                "kind",
                "name",
                "duration_ms",
                "thread_id",
                "thread_name",
                "metadata_json",
            ],
        )
        if self.paths.events_csv.stat().st_size == 0:
            self._csv.writeheader()
        self._slow_jsonl = self.paths.slow_events_jsonl.open("a", encoding="utf-8")
        self._slow_csv_file = self.paths.slow_events_csv.open("a", encoding="utf-8", newline="")
        self._slow_csv = csv.DictWriter(
            self._slow_csv_file,
            fieldnames=[
                "index",
                "timestamp_iso",
                "name",
                "duration_ms",
                "threshold_ms",
                "thread_id",
                "thread_name",
                "metadata_json",
            ],
        )
        if self.paths.slow_events_csv.stat().st_size == 0:
            self._slow_csv.writeheader()
        self._write_metadata()

    @staticmethod
    def _prepare_paths(root: Path) -> PerfPaths:
        root.mkdir(parents=True, exist_ok=True)
        return PerfPaths(
            root=root,
            events_jsonl=root / "events.jsonl",
            events_csv=root / "events.csv",
            summary_json=root / "summary.json",
            metadata_json=root / "metadata.json",
            slow_events_jsonl=root / "slow_events.jsonl",
            slow_events_csv=root / "slow_events.csv",
            responsiveness_events_jsonl=root / "responsiveness_events.jsonl",
            responsiveness_summary_csv=root / "responsiveness_summary.csv",
            responsiveness_summary_json=root / "responsiveness_summary.json",
        )

    def _write_metadata(self) -> None:
        payload = {
            "schema_version": self.schema_version,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "pid": os.getpid(),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "env": {
                "MOLEVIA_PERF_TRACE": os.environ.get("MOLEVIA_PERF_TRACE", ""),
                "MOLEVIA_PERF_TRACE_DIR": os.environ.get("MOLEVIA_PERF_TRACE_DIR", ""),
                "MOLEVIA_UX_TRACE": os.environ.get("MOLEVIA_UX_TRACE", ""),
                "MOLEVIA_PERF_SLOW_SPAN_MS": os.environ.get("MOLEVIA_PERF_SLOW_SPAN_MS", ""),
                "MOLEVIA_UX_EVENT_SLOW_MS": os.environ.get("MOLEVIA_UX_EVENT_SLOW_MS", ""),
            },
            "paths": self.paths.as_dict(),
        }
        self.paths.metadata_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def span(self, name: str, **metadata: Any) -> "_PerfSpan":
        return _PerfSpan(self, name=name, metadata=metadata)

    def event(self, name: str, **metadata: Any) -> None:
        self.record(kind="event", name=name, duration_ms=None, metadata=metadata)

    def record(self, *, kind: str, name: str, duration_ms: float | None, metadata: Mapping[str, Any] | None = None) -> None:
        if self._closed:
            return
        now_iso = datetime.now(timezone.utc).isoformat()
        thread = threading.current_thread()
        metadata_safe = _json_safe(_merge_operation_metadata(metadata))
        with self._lock:
            self._event_count += 1
            index = self._event_count
            payload = {
                "schema_version": self.schema_version,
                "index": index,
                "timestamp_iso": now_iso,
                "kind": str(kind),
                "name": str(name),
                "duration_ms": None if duration_ms is None else float(duration_ms),
                "pid": os.getpid(),
                "thread_id": thread.ident,
                "thread_name": thread.name,
                "metadata": metadata_safe,
            }
            self._jsonl.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            self._csv.writerow(
                {
                    "index": index,
                    "timestamp_iso": now_iso,
                    "kind": str(kind),
                    "name": str(name),
                    "duration_ms": "" if duration_ms is None else f"{float(duration_ms):.6f}",
                    "thread_id": thread.ident,
                    "thread_name": thread.name,
                    "metadata_json": json.dumps(metadata_safe, ensure_ascii=False, sort_keys=True),
                }
            )
            if duration_ms is not None:
                agg = self._aggregates.setdefault(
                    str(name),
                    {"count": 0.0, "total_ms": 0.0, "min_ms": float("inf"), "max_ms": 0.0},
                )
                dur = float(duration_ms)
                agg["count"] += 1.0
                agg["total_ms"] += dur
                agg["min_ms"] = min(agg["min_ms"], dur)
                agg["max_ms"] = max(agg["max_ms"], dur)
                threshold = float(metadata_safe.get("slow_threshold_ms") or slow_span_threshold_ms())
                self._record_slow_event(payload, threshold_ms=threshold)
            self._jsonl.flush()
            self._csv_file.flush()

    def _record_slow_event(self, payload: Mapping[str, Any], *, threshold_ms: float) -> None:
        duration_ms = payload.get("duration_ms")
        if duration_ms is None:
            return
        try:
            duration = float(duration_ms)
        except Exception:
            return
        if threshold_ms <= 0.0 or duration < threshold_ms:
            return
        self._slow_event_count += 1
        slow_payload = dict(payload)
        slow_payload["slow_index"] = self._slow_event_count
        slow_payload["threshold_ms"] = float(threshold_ms)
        self._slow_jsonl.write(json.dumps(slow_payload, ensure_ascii=False, sort_keys=True) + "\n")
        self._slow_csv.writerow(
            {
                "index": slow_payload.get("index"),
                "timestamp_iso": slow_payload.get("timestamp_iso"),
                "name": slow_payload.get("name"),
                "duration_ms": f"{duration:.6f}",
                "threshold_ms": f"{float(threshold_ms):.6f}",
                "thread_id": slow_payload.get("thread_id"),
                "thread_name": slow_payload.get("thread_name"),
                "metadata_json": json.dumps(slow_payload.get("metadata") or {}, ensure_ascii=False, sort_keys=True),
            }
        )
        self._slow_jsonl.flush()
        self._slow_csv_file.flush()

    def summary(self) -> Dict[str, Any]:
        with self._lock:
            spans: Dict[str, Dict[str, float]] = {}
            for name, agg in sorted(self._aggregates.items()):
                count = int(agg["count"])
                total = float(agg["total_ms"])
                spans[name] = {
                    "count": count,
                    "total_ms": total,
                    "mean_ms": total / count if count else 0.0,
                    "min_ms": 0.0 if agg["min_ms"] == float("inf") else float(agg["min_ms"]),
                    "max_ms": float(agg["max_ms"]),
                }
            return {
                "schema_version": self.schema_version,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "event_count": int(self._event_count),
                "slow_event_count": int(self._slow_event_count),
                "slow_span_threshold_ms": slow_span_threshold_ms(),
                "ux_event_threshold_ms": ux_event_threshold_ms(),
                "paths": self.paths.as_dict(),
                "spans": spans,
            }

    def flush_summary(self) -> Dict[str, Any]:
        payload = self.summary()
        self.paths.summary_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return payload

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            try:
                self.flush_summary()
            finally:
                self._closed = True
                try:
                    self._jsonl.close()
                finally:
                    try:
                        self._csv_file.close()
                    finally:
                        try:
                            self._slow_jsonl.close()
                        finally:
                            self._slow_csv_file.close()


class _PerfSpan:
    def __init__(self, trace: PerformanceTrace, *, name: str, metadata: Mapping[str, Any] | None = None) -> None:
        self._trace = trace
        self._name = str(name)
        self._metadata = dict(metadata or {})
        self._start = 0.0
        self._auto_operation: _UxOperation | None = None

    def __enter__(self) -> "_PerfSpan":
        self._auto_operation = _auto_ux_operation_for_span(self._name)
        if self._auto_operation is not None:
            self._auto_operation.__enter__()
        self._start = time.perf_counter()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        duration_ms = (time.perf_counter() - self._start) * 1000.0
        metadata = dict(self._metadata)
        if exc_type is not None:
            metadata["exception_type"] = getattr(exc_type, "__name__", str(exc_type))
        try:
            self._trace.record(kind="span", name=self._name, duration_ms=duration_ms, metadata=metadata)
        finally:
            if self._auto_operation is not None:
                self._auto_operation.__exit__(exc_type, exc, tb)
        return False


@contextmanager
def _noop_span() -> Iterator[None]:
    yield None


def get_perf_trace() -> PerformanceTrace | None:
    global _GLOBAL_TRACE
    if not _env_enabled():
        return None
    if _GLOBAL_TRACE is not None:
        return _GLOBAL_TRACE
    with _GLOBAL_LOCK:
        if _GLOBAL_TRACE is None:
            _GLOBAL_TRACE = PerformanceTrace()
            atexit.register(_GLOBAL_TRACE.close)
        return _GLOBAL_TRACE


def perf_trace_enabled() -> bool:
    return get_perf_trace() is not None


def ux_trace_enabled() -> bool:
    return _ux_env_enabled()


def perf_trace_paths() -> Dict[str, str]:
    trace = get_perf_trace()
    return trace.paths.as_dict() if trace is not None else {}


def perf_event(name: str, **metadata: Any) -> None:
    trace = get_perf_trace()
    if trace is not None:
        trace.event(name, **metadata)


def perf_span(name: str, **metadata: Any):
    trace = get_perf_trace()
    if trace is None:
        return _noop_span()
    return trace.span(name, **metadata)


def flush_perf_summary() -> Dict[str, Any]:
    trace = get_perf_trace()
    if trace is None:
        return {}
    return trace.flush_summary()


def perf_record_duration(name: str, duration_ms: float, **metadata: Any) -> None:
    trace = get_perf_trace()
    if trace is not None:
        trace.record(kind="span", name=name, duration_ms=float(duration_ms), metadata=metadata)


def perf_traced_method(name: str):
    """Decorate instance methods with a static performance span name."""

    def decorator(func):
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any):
            with perf_span(name):
                return func(*args, **kwargs)

        return wrapper

    return decorator


def reset_perf_trace_for_tests() -> None:
    global _GLOBAL_TRACE
    try:
        from molecule_editor.core.ux_responsiveness import reset_ux_responsiveness_for_tests

        reset_ux_responsiveness_for_tests()
    except Exception:
        pass
    with _GLOBAL_LOCK:
        if _GLOBAL_TRACE is not None:
            _GLOBAL_TRACE.close()
        _GLOBAL_TRACE = None
