from __future__ import annotations

"""Opt-in UX input responsiveness tracing.

This module measures whether Molevia follows user input, not merely which
internal span took a long time.  It is intentionally inactive unless
``MOLEVIA_UX_TRACE`` is enabled.  The public API is small so later workflow
modules can mark concrete phases without coupling themselves to the trace file
format.
"""

import atexit
import csv
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time
from typing import Any, Dict, Iterator, Mapping

_INPUT_COUNTER = 0
_INPUT_COUNTER_LOCK = threading.Lock()
_INPUT_LOCAL = threading.local()
_GLOBAL_TRACE: "UxResponsivenessTrace | None" = None
_GLOBAL_LOCK = threading.Lock()
_INPUT_CONTEXTS: dict[str, "UxInputContext"] = {}
_INPUT_CONTEXTS_LOCK = threading.RLock()

_PHASES = (
    "input_received",
    "input_accepted",
    "first_feedback",
    "state_commit",
    "visual_commit_requested",
    "visual_commit_done",
    "settled",
    "blocked",
    "coalesced",
    "dropped",
    "stale_commit",
    "user_wait_start",
    "user_wait_end",
    "background_start",
    "background_progress",
    "background_done",
    "excluded",
    "backlog",
    "measurement_warning",
)
_SUMMARY_FIELDS = [
    "input_id",
    "input_type",
    "input_category",
    "input_subtype",
    "input_name",
    "burst_id",
    "gesture_id",
    "interaction_id",
    "parent_input_id",
    "commit_input_id",
    "operation_id",
    "operation_name",
    "operation_root_name",
    "input_to_first_feedback_ms",
    "input_to_state_commit_ms",
    "input_to_visual_commit_ms",
    "input_to_settled_ms",
    "effective_latency_ms",
    "excluded_from_latency_ranking",
    "exclusion_reason",
    "excluded_user_wait_ms",
    "gesture_duration_ms",
    "frame_visual_commit_p50_ms",
    "frame_visual_commit_p95_ms",
    "frame_visual_commit_max_ms",
    "max_frame_gap_ms",
    "missed_frame_count_33ms",
    "missed_frame_count_50ms",
    "max_backlog_depth",
    "coalesced_input_count",
    "dropped_input_count",
    "stale_visual_commit_count",
    "blocked_input_event_count",
    "final_committed_count",
    "tree_keypress_count",
    "final_commit_latency_ms",
    "lazy_resolve_count",
    "metadata_json",
]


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


def _next_input_id(input_type: str) -> str:
    global _INPUT_COUNTER
    normalized = "".join(ch if ch.isalnum() else "_" for ch in str(input_type).lower()).strip("_") or "input"
    with _INPUT_COUNTER_LOCK:
        _INPUT_COUNTER += 1
        seq = _INPUT_COUNTER
    return f"in{seq:06d}_{normalized[:48]}"


_CONTINUOUS_INPUT_TYPES = {
    "viewport_drag",
    "viewport_wheel",
    "slider_drag",
    "tree_key_repeat_burst",
}
_COMMIT_AFTER_BURST_TYPES = {
    "tree_navigation_final_commit",
    "slider_release_commit",
}
_USER_WAIT_INPUT_TYPES = {
    "file_dialog_open",
    "modal_dialog_wait",
    "context_menu_user_wait",
    "menu_popup_user_wait",
}
_BACKGROUND_INPUT_TYPES = {
    "file_open_worker",
    "parser_worker",
    "lazy_prefetch",
}


def infer_input_category(input_type: str, metadata: Mapping[str, Any] | None = None) -> str:
    """Return the v3 input category for an input transaction.

    Existing 1.1.126-1.1.134 call sites did not pass ``input_category``.
    Keep those logs useful by deriving a conservative category from the input
    type, while letting new call sites override the value explicitly.
    """

    explicit = str((metadata or {}).get("input_category") or "").strip()
    if explicit:
        return explicit
    lowered = str(input_type or "").lower()
    if lowered in _USER_WAIT_INPUT_TYPES or any(token in lowered for token in ("dialog", "context_menu", "menu_popup", "user_wait")):
        return "user_wait"
    if lowered in _BACKGROUND_INPUT_TYPES or any(token in lowered for token in ("worker", "background", "prefetch")):
        return "background"
    if lowered in _COMMIT_AFTER_BURST_TYPES or "final_commit" in lowered or "release_commit" in lowered:
        return "commit_after_burst"
    if lowered in _CONTINUOUS_INPUT_TYPES or lowered in {"tree_navigation"} or any(
        token in lowered for token in ("drag", "wheel", "key_repeat", "burst", "continuous")
    ):
        return "continuous"
    return "discrete"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _perf_counter_ms() -> float:
    return time.perf_counter() * 1000.0


def _ux_enabled() -> bool:
    from molecule_editor.core.performance import ux_trace_enabled

    return bool(ux_trace_enabled())


def _operation_metadata() -> Dict[str, Any]:
    from molecule_editor.core.performance import current_ux_operation_metadata

    return dict(current_ux_operation_metadata())


@dataclass
class UxInputContext:
    input_id: str
    input_type: str
    input_category: str
    input_name: str
    burst_id: str
    start_ms: float
    metadata: Dict[str, Any] = field(default_factory=dict)
    operation_metadata: Dict[str, Any] = field(default_factory=dict)
    phase_times: Dict[str, float] = field(default_factory=dict)
    phase_history: Dict[str, list[float]] = field(default_factory=dict)
    max_backlog_depth: int = 0
    coalesced_input_count: int = 0
    dropped_input_count: int = 0
    stale_visual_commit_count: int = 0
    blocked_input_event_count: int = 0
    final_committed_count: int = 0
    visual_commit_pending_count: int = 0
    visual_commit_request_times: list[float] = field(default_factory=list)
    visual_commit_done_times: list[float] = field(default_factory=list)
    visual_commit_frame_latencies: list[float] = field(default_factory=list)
    excluded_user_wait_ms: float = 0.0
    user_wait_start_ms: float | None = None
    user_wait_reason: str = ""
    excluded_from_latency_ranking: bool = False
    exclusion_reason: str = ""
    measurement_warnings: list[str] = field(default_factory=list)
    settled: bool = False

    def elapsed_ms(self, at_ms: float | None = None) -> float:
        return float((self.start_ms if at_ms is None else at_ms) - self.start_ms)


def _input_stack() -> list[UxInputContext]:
    stack = getattr(_INPUT_LOCAL, "stack", None)
    if stack is None:
        stack = []
        _INPUT_LOCAL.stack = stack
    return stack




def _register_input_context(context: UxInputContext) -> None:
    with _INPUT_CONTEXTS_LOCK:
        _INPUT_CONTEXTS[context.input_id] = context


def _unregister_input_context(context: UxInputContext) -> None:
    with _INPUT_CONTEXTS_LOCK:
        existing = _INPUT_CONTEXTS.get(context.input_id)
        if existing is context:
            _INPUT_CONTEXTS.pop(context.input_id, None)


def _context_from_metadata(metadata: Mapping[str, Any] | None) -> UxInputContext | None:
    input_id = str((metadata or {}).get("input_id") or "")
    if not input_id:
        return None
    with _INPUT_CONTEXTS_LOCK:
        return _INPUT_CONTEXTS.get(input_id)


def _push_context(context: UxInputContext) -> None:
    stack = _input_stack()
    if not stack or stack[-1] is not context:
        stack.append(context)


def _pop_context(context: UxInputContext) -> None:
    stack = _input_stack()
    if stack and stack[-1] is context:
        stack.pop()
    elif context in stack:
        stack.remove(context)

def current_ux_input() -> UxInputContext | None:
    stack = getattr(_INPUT_LOCAL, "stack", None)
    if not stack:
        return None
    return stack[-1]


def current_ux_input_metadata() -> Dict[str, Any]:
    context = current_ux_input()
    if context is None:
        return {}
    metadata: Dict[str, Any] = {
        "input_id": context.input_id,
        "input_type": context.input_type,
        "input_category": context.input_category,
        "input_name": context.input_name,
        "input_burst_id": context.burst_id,
        "burst_id": context.burst_id,
        "gesture_id": context.metadata.get("gesture_id", ""),
        "parent_input_id": context.metadata.get("parent_input_id", ""),
        "commit_input_id": context.metadata.get("commit_input_id", ""),
    }
    metadata.update(context.metadata)
    metadata.update(context.operation_metadata)
    return metadata


class UxResponsivenessTrace:
    """Thread-safe writer for UX input responsiveness events."""

    schema_version = 3

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.events_jsonl = self.root / "responsiveness_events.jsonl"
        self.summary_csv = self.root / "responsiveness_summary.csv"
        self.summary_json = self.root / "responsiveness_summary.json"
        self._lock = threading.RLock()
        self._event_count = 0
        self._summary_count = 0
        self._closed = False
        self._events_file = self.events_jsonl.open("a", encoding="utf-8")
        self._summary_file = self.summary_csv.open("a", encoding="utf-8", newline="")
        self._summary_csv = csv.DictWriter(self._summary_file, fieldnames=_SUMMARY_FIELDS)
        if self.summary_csv.stat().st_size == 0:
            self._summary_csv.writeheader()
        self._aggregates: Dict[str, Dict[str, Any]] = {}

    def paths(self) -> Dict[str, str]:
        return {
            "responsiveness_events_jsonl": str(self.events_jsonl),
            "responsiveness_summary_csv": str(self.summary_csv),
            "responsiveness_summary_json": str(self.summary_json),
        }

    def event(self, context: UxInputContext, phase: str, **metadata: Any) -> None:
        if self._closed:
            return
        now_ms = _perf_counter_ms()
        phase_name = str(phase)
        context.phase_times.setdefault(phase_name, now_ms)
        context.phase_history.setdefault(phase_name, []).append(now_ms)
        if phase_name == "visual_commit_requested":
            context.visual_commit_request_times.append(now_ms)
        elif phase_name == "visual_commit_done":
            context.visual_commit_done_times.append(now_ms)
            if context.visual_commit_request_times:
                request_ms = context.visual_commit_request_times.pop(0)
                context.visual_commit_frame_latencies.append(max(0.0, now_ms - request_ms))
        payload_metadata = dict(context.metadata)
        payload_metadata.update(context.operation_metadata)
        payload_metadata.update(_json_safe(metadata))
        payload_metadata.setdefault("input_category", context.input_category)
        payload_metadata.setdefault("excluded_from_latency_ranking", bool(context.excluded_from_latency_ranking))
        if context.exclusion_reason:
            payload_metadata.setdefault("exclusion_reason", context.exclusion_reason)
        payload = {
            "schema_version": self.schema_version,
            "index": 0,
            "timestamp_iso": _utc_now_iso(),
            "kind": "ux_input_phase",
            "phase": phase_name,
            "input_id": context.input_id,
            "input_type": context.input_type,
            "input_category": context.input_category,
            "input_name": context.input_name,
            "burst_id": context.burst_id,
            "elapsed_ms": max(0.0, now_ms - context.start_ms),
            "metadata": _json_safe(payload_metadata),
        }
        with self._lock:
            self._event_count += 1
            payload["index"] = self._event_count
            self._events_file.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            self._events_file.flush()
        if phase_name == "settled":
            self.write_summary(context)

    def write_summary(self, context: UxInputContext) -> None:
        with self._lock:
            self._summary_count += 1
            row = _summary_row(context)
            self._summary_csv.writerow(row)
            self._summary_file.flush()
            self._add_aggregate(row)
            self.flush_summary_json()

    def _add_aggregate(self, row: Mapping[str, Any]) -> None:
        input_type = str(row.get("input_type") or "")
        agg = self._aggregates.setdefault(
            input_type,
            {
                "count": 0,
                "input_category": str(row.get("input_category") or "unknown"),
                "max_backlog_depth": 0,
                "coalesced_input_count": 0,
                "dropped_input_count": 0,
                "stale_visual_commit_count": 0,
                "blocked_input_event_count": 0,
                "excluded_transaction_count": 0,
                "excluded_user_wait_ms": 0.0,
                "first_feedback_samples": [],
                "visual_commit_samples": [],
                "settled_samples": [],
                "effective_latency_samples": [],
            },
        )
        agg["count"] += 1
        if str(row.get("excluded_from_latency_ranking") or "").lower() in {"1", "true", "yes"}:
            agg["excluded_transaction_count"] += 1
        try:
            agg["excluded_user_wait_ms"] += float(row.get("excluded_user_wait_ms") or 0.0)
        except Exception:
            pass
        agg["max_backlog_depth"] = max(int(agg["max_backlog_depth"]), int(row.get("max_backlog_depth") or 0))
        for key in ("coalesced_input_count", "dropped_input_count", "stale_visual_commit_count", "blocked_input_event_count"):
            agg[key] += int(row.get(key) or 0)
        for key, sample_key in (
            ("input_to_first_feedback_ms", "first_feedback_samples"),
            ("input_to_visual_commit_ms", "visual_commit_samples"),
            ("input_to_settled_ms", "settled_samples"),
            ("effective_latency_ms", "effective_latency_samples"),
        ):
            value = row.get(key)
            if value not in (None, ""):
                try:
                    agg[sample_key].append(float(value))
                except Exception:
                    pass

    def flush_summary_json(self) -> None:
        payload = {
            "schema_version": self.schema_version,
            "updated_at": _utc_now_iso(),
            "event_count": self._event_count,
            "transaction_count": self._summary_count,
            "inputs": {key: _aggregate_summary(value) for key, value in sorted(self._aggregates.items())},
            "paths": self.paths(),
        }
        self.summary_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            try:
                self.flush_summary_json()
            finally:
                self._closed = True
                try:
                    self._events_file.close()
                finally:
                    self._summary_file.close()


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    idx = int(round(float(fraction) * (len(ordered) - 1)))
    idx = max(0, min(len(ordered) - 1, idx))
    return ordered[idx]


def _aggregate_summary(agg: Mapping[str, Any]) -> Dict[str, Any]:
    first = list(agg.get("first_feedback_samples") or [])
    visual = list(agg.get("visual_commit_samples") or [])
    settled = list(agg.get("settled_samples") or [])
    return {
        "count": int(agg.get("count") or 0),
        "input_category": str(agg.get("input_category") or "unknown"),
        "input_to_first_feedback_ms": _latency_summary(first),
        "input_to_visual_commit_ms": _latency_summary(visual),
        "input_to_settled_ms": _latency_summary(settled),
        "effective_latency_ms": _latency_summary(list(agg.get("effective_latency_samples") or [])),
        "max_backlog_depth": int(agg.get("max_backlog_depth") or 0),
        "coalesced_input_count": int(agg.get("coalesced_input_count") or 0),
        "dropped_input_count": int(agg.get("dropped_input_count") or 0),
        "stale_visual_commit_count": int(agg.get("stale_visual_commit_count") or 0),
        "blocked_input_event_count": int(agg.get("blocked_input_event_count") or 0),
        "excluded_transaction_count": int(agg.get("excluded_transaction_count") or 0),
        "excluded_user_wait_ms": float(agg.get("excluded_user_wait_ms") or 0.0),
    }


def _latency_summary(values: list[float]) -> Dict[str, float]:
    return {
        "p50": _percentile(values, 0.50),
        "p90": _percentile(values, 0.90),
        "p95": _percentile(values, 0.95),
        "p99": _percentile(values, 0.99),
        "max": max(values) if values else 0.0,
    }


def _bool_csv(value: bool) -> str:
    return "1" if bool(value) else "0"


def _float_csv(value: float | int | None) -> str:
    if value is None:
        return ""
    try:
        return f"{float(value):.6f}"
    except Exception:
        return ""


def _frame_gap_metrics(context: UxInputContext) -> Dict[str, Any]:
    done_times = list(context.visual_commit_done_times)
    gaps = [max(0.0, done_times[idx] - done_times[idx - 1]) for idx in range(1, len(done_times))]
    frame_latencies = list(context.visual_commit_frame_latencies)
    return {
        "frame_visual_commit_p50_ms": _percentile(frame_latencies, 0.50) if frame_latencies else None,
        "frame_visual_commit_p95_ms": _percentile(frame_latencies, 0.95) if frame_latencies else None,
        "frame_visual_commit_max_ms": max(frame_latencies) if frame_latencies else None,
        "max_frame_gap_ms": max(gaps) if gaps else None,
        "missed_frame_count_33ms": sum(1 for gap in gaps if gap > 33.0),
        "missed_frame_count_50ms": sum(1 for gap in gaps if gap > 50.0),
    }


def _summary_row(context: UxInputContext) -> Dict[str, Any]:
    def elapsed(phase: str) -> str:
        value = context.phase_times.get(phase)
        if value is None:
            return ""
        return f"{max(0.0, value - context.start_ms):.6f}"

    if context.user_wait_start_ms is not None:
        end_ms = context.phase_times.get("settled") or _perf_counter_ms()
        context.excluded_user_wait_ms += max(0.0, float(end_ms - context.user_wait_start_ms))
        context.user_wait_start_ms = None
    md = dict(context.metadata)
    md.update(context.operation_metadata)
    input_category = context.input_category or infer_input_category(context.input_type, md)
    raw_end = context.phase_times.get("settled") or context.phase_times.get("visual_commit_done") or context.phase_times.get("state_commit")
    effective_latency = None
    if raw_end is not None:
        effective_latency = max(0.0, float(raw_end - context.start_ms) - float(context.excluded_user_wait_ms))
    frame_metrics = _frame_gap_metrics(context)
    if input_category == "user_wait":
        context.excluded_from_latency_ranking = True
        if not context.exclusion_reason:
            context.exclusion_reason = "user_wait_category"
    if context.excluded_user_wait_ms > 0.0:
        context.excluded_from_latency_ranking = True
        if not context.exclusion_reason:
            context.exclusion_reason = "contains_user_wait"
    md.setdefault("input_category", input_category)
    md.setdefault("excluded_from_latency_ranking", bool(context.excluded_from_latency_ranking))
    if context.exclusion_reason:
        md.setdefault("exclusion_reason", context.exclusion_reason)
    if context.measurement_warnings:
        md.setdefault("measurement_warnings", list(context.measurement_warnings))
    final_commit_latency_value = md.get("final_commit_latency_ms")
    if final_commit_latency_value in (None, "") and input_category == "commit_after_burst":
        commit_end = context.phase_times.get("state_commit") or context.phase_times.get("visual_commit_done") or context.phase_times.get("settled")
        if commit_end is not None:
            final_commit_latency_value = max(0.0, float(commit_end - context.start_ms))
    return {
        "input_id": context.input_id,
        "input_type": context.input_type,
        "input_category": input_category,
        "input_subtype": md.get("input_subtype", ""),
        "input_name": context.input_name,
        "burst_id": context.burst_id,
        "gesture_id": md.get("gesture_id", ""),
        "interaction_id": md.get("interaction_id", ""),
        "parent_input_id": md.get("parent_input_id", ""),
        "commit_input_id": md.get("commit_input_id", ""),
        "operation_id": context.operation_metadata.get("operation_id", ""),
        "operation_name": context.operation_metadata.get("operation_name", ""),
        "operation_root_name": context.operation_metadata.get("operation_root_name", ""),
        "input_to_first_feedback_ms": elapsed("first_feedback"),
        "input_to_state_commit_ms": elapsed("state_commit"),
        "input_to_visual_commit_ms": elapsed("visual_commit_done"),
        "input_to_settled_ms": elapsed("settled"),
        "effective_latency_ms": _float_csv(effective_latency),
        "excluded_from_latency_ranking": _bool_csv(context.excluded_from_latency_ranking),
        "exclusion_reason": context.exclusion_reason,
        "excluded_user_wait_ms": _float_csv(context.excluded_user_wait_ms),
        "gesture_duration_ms": elapsed("settled") if input_category == "continuous" else "",
        "frame_visual_commit_p50_ms": _float_csv(frame_metrics["frame_visual_commit_p50_ms"]),
        "frame_visual_commit_p95_ms": _float_csv(frame_metrics["frame_visual_commit_p95_ms"]),
        "frame_visual_commit_max_ms": _float_csv(frame_metrics["frame_visual_commit_max_ms"]),
        "max_frame_gap_ms": _float_csv(frame_metrics["max_frame_gap_ms"]),
        "missed_frame_count_33ms": int(frame_metrics["missed_frame_count_33ms"]),
        "missed_frame_count_50ms": int(frame_metrics["missed_frame_count_50ms"]),
        "max_backlog_depth": int(context.max_backlog_depth),
        "coalesced_input_count": int(context.coalesced_input_count),
        "dropped_input_count": int(context.dropped_input_count),
        "stale_visual_commit_count": int(context.stale_visual_commit_count),
        "blocked_input_event_count": int(context.blocked_input_event_count),
        "final_committed_count": int(context.final_committed_count),
        "tree_keypress_count": int(md.get("tree_keypress_count") or md.get("key_count") or 0),
        "final_commit_latency_ms": _float_csv(final_commit_latency_value),
        "lazy_resolve_count": int(md.get("lazy_resolve_count") or 0),
        "metadata_json": json.dumps(_json_safe(md), ensure_ascii=False, sort_keys=True),
    }




def _active_input_ttl_ms() -> float:
    """Maximum age for attributing deferred visual commits to one input.

    A deferred render may legitimately complete after the Qt event returns, but
    a visual commit that arrives many seconds later is almost always a stale
    attribution from a previous button/menu transaction.  Keep this configurable
    for tests and for future tuning without changing normal UX behavior.
    """

    raw = os.environ.get("MOLEVIA_UX_ACTIVE_INPUT_TTL_MS", "2000")
    try:
        value = float(raw)
    except Exception:
        value = 2000.0
    return max(100.0, value)


def _visual_commit_stale_reason(context: UxInputContext, *, now_ms: float | None = None) -> tuple[str, float]:
    """Return a stale-attribution reason and age, or ("", age).

    Continuous gestures can naturally last longer than the TTL; evaluate those
    by request->done age rather than transaction age.  Discrete transactions are
    allowed to wait for one render tick, not to absorb an unrelated render many
    seconds later.
    """

    now = _perf_counter_ms() if now_ms is None else float(now_ms)
    ttl = _active_input_ttl_ms()
    newest_request_ms = context.visual_commit_request_times[0] if context.visual_commit_request_times else None
    request_age_ms = max(0.0, now - newest_request_ms) if newest_request_ms is not None else 0.0
    transaction_age_ms = max(0.0, now - context.start_ms)
    category = str(context.input_category or "").lower()
    input_type = str(context.input_type or "").lower()

    if context.user_wait_start_ms is not None and category != "continuous":
        return "visual_commit_during_user_wait", transaction_age_ms
    if newest_request_ms is not None and request_age_ms > ttl:
        return "stale_visual_commit_request_ttl", request_age_ms
    if newest_request_ms is None and category not in {"continuous", "background"} and transaction_age_ms > ttl:
        return "stale_visual_commit_without_request_ttl", transaction_age_ms
    if category == "discrete" and transaction_age_ms > max(ttl * 3.0, 5000.0) and not any(token in input_type for token in ("file_open", "worker")):
        return "stale_active_input_ttl", transaction_age_ms
    return "", max(request_age_ms, transaction_age_ms)


def _mark_stale_visual_commit(context: UxInputContext, reason: str, age_ms: float, **metadata: Any) -> None:
    """Record a stale visual commit without turning it into latency."""

    if context.visual_commit_pending_count > 0:
        context.visual_commit_pending_count -= 1
    if context.visual_commit_request_times:
        context.visual_commit_request_times.pop(0)
    context.stale_visual_commit_count += 1
    context.excluded_from_latency_ranking = True
    if not context.exclusion_reason:
        context.exclusion_reason = "stale_visual_commit_attribution"
    warning = str(reason or "stale_visual_commit_attribution")
    context.measurement_warnings.append(warning)
    ux_input_phase(
        "stale_commit",
        reason=warning,
        stale_age_ms=age_ms,
        excluded_from_latency_ranking=True,
        **metadata,
    )


def _get_trace() -> UxResponsivenessTrace | None:
    global _GLOBAL_TRACE
    if not _ux_enabled():
        return None
    if _GLOBAL_TRACE is not None:
        return _GLOBAL_TRACE
    with _GLOBAL_LOCK:
        if _GLOBAL_TRACE is None:
            from molecule_editor.core.performance import get_perf_trace

            perf_trace = get_perf_trace()
            if perf_trace is None:
                return None
            _GLOBAL_TRACE = UxResponsivenessTrace(perf_trace.paths.root)
            atexit.register(_GLOBAL_TRACE.close)
    return _GLOBAL_TRACE


class _UxInputTransaction:
    def __init__(self, input_type: str, input_name: str = "", burst_id: str = "", metadata: Mapping[str, Any] | None = None) -> None:
        self.input_type = str(input_type or "input")
        self.input_name = str(input_name or "")
        self.burst_id = str(burst_id or "")
        self.metadata = dict(metadata or {})
        self.context: UxInputContext | None = None

    def __enter__(self) -> UxInputContext:
        trace = _get_trace()
        input_category = infer_input_category(self.input_type, self.metadata)
        self.metadata.setdefault("input_category", input_category)
        context = UxInputContext(
            input_id=_next_input_id(self.input_type),
            input_type=self.input_type,
            input_category=input_category,
            input_name=self.input_name,
            burst_id=self.burst_id,
            start_ms=_perf_counter_ms(),
            metadata=_json_safe(self.metadata),
            operation_metadata=_operation_metadata(),
        )
        self.context = context
        if trace is not None:
            _register_input_context(context)
            trace.event(context, "input_received")
        _push_context(context)
        return context

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        context = self.context
        if context is not None:
            if exc_type is not None:
                ux_input_blocked(reason="exception", exception_type=getattr(exc_type, "__name__", str(exc_type)))
            if "settled" not in context.phase_times and int(getattr(context, "visual_commit_pending_count", 0)) <= 0:
                ux_input_phase("settled", auto=True, exception=bool(exc_type))
                context.settled = True
                _unregister_input_context(context)
            _pop_context(context)
        return False


def ux_input_transaction(input_type: str, input_name: str = "", burst_id: str = "", **metadata: Any) -> _UxInputTransaction:
    """Start a UX input transaction if UX tracing is enabled.

    The context object is cheap when tracing is disabled, so call sites may use
    it directly around keyboard, mouse, tree, or action handlers.
    """

    return _UxInputTransaction(input_type, input_name=input_name, burst_id=burst_id, metadata=metadata)


def ux_input_begin(input_type: str, input_name: str = "", burst_id: str = "", **metadata: Any) -> UxInputContext:
    """Create a retained input context for multi-event gestures/bursts.

    Unlike :func:`ux_input_transaction`, the returned context is not kept on the
    thread-local stack.  Callers should activate it only around the short phase
    they are currently committing by using :func:`ux_input_context`.  This keeps
    unrelated Qt callbacks from being accidentally attributed to a long-running
    key-repeat burst while still allowing deferred timers/renders to complete the
    original input transaction.
    """

    input_category = infer_input_category(input_type, metadata)
    metadata = dict(metadata or {})
    metadata.setdefault("input_category", input_category)
    context = UxInputContext(
        input_id=_next_input_id(input_type),
        input_type=str(input_type or "input"),
        input_category=input_category,
        input_name=str(input_name or ""),
        burst_id=str(burst_id or ""),
        start_ms=_perf_counter_ms(),
        metadata=_json_safe(metadata),
        operation_metadata=_operation_metadata(),
    )
    trace = _get_trace()
    if trace is not None:
        _register_input_context(context)
        trace.event(context, "input_received")
    return context


@contextmanager
def ux_input_context(context: UxInputContext | None) -> Iterator[None]:
    """Temporarily make a retained UX input context current."""

    if context is None:
        yield None
        return
    _push_context(context)
    try:
        yield None
    finally:
        _pop_context(context)


def ux_input_settled_if_no_pending(context: UxInputContext | None, **metadata: Any) -> None:
    """Settle a retained context only when no visual commit is pending.

    Render coalescing may hold the transaction open after the Qt event or tree
    burst has logically finished.  In that case the deferred render flush will
    call ``visual_commit_done`` and ``settled`` using the stored ``input_id``.
    """

    if context is None or context.settled or "settled" in context.phase_times:
        return
    if int(getattr(context, "visual_commit_pending_count", 0)) > 0:
        return
    with ux_input_context(context):
        ux_input_settled(**metadata)


@contextmanager
def ux_input_context_from_metadata(metadata: Mapping[str, Any] | None) -> Iterator[None]:
    """Temporarily restore an input transaction for deferred Qt/VTK work.

    Render coalescing and worker callbacks often finish after the originating
    Qt input event has returned.  The input context is kept in a small registry
    until it reaches ``settled`` so those deferred completions can still write
    ``visual_commit_done`` and final summary rows.
    """

    context = _context_from_metadata(metadata)
    if context is None:
        yield None
        return
    _push_context(context)
    try:
        yield None
    finally:
        _pop_context(context)


def ux_input_phase(phase: str, **metadata: Any) -> None:
    context = current_ux_input()
    if context is None:
        return
    trace = _get_trace()
    if trace is None:
        return
    trace.event(context, str(phase), **metadata)


def ux_input_exclude_latency(reason: str = "", **metadata: Any) -> None:
    """Mark the current transaction as excluded from UX latency rankings."""

    context = current_ux_input()
    if context is None:
        return
    context.excluded_from_latency_ranking = True
    if reason and not context.exclusion_reason:
        context.exclusion_reason = str(reason)
    ux_input_phase("excluded", reason=reason, **metadata)


def ux_input_measurement_warning(reason: str = "", **metadata: Any) -> None:
    """Record a non-fatal trace quality issue on the current transaction."""

    context = current_ux_input()
    if context is None:
        return
    if reason:
        context.measurement_warnings.append(str(reason))
    ux_input_phase("measurement_warning", reason=reason, **metadata)


def ux_input_update_metadata(**metadata: Any) -> None:
    """Merge lightweight measurement metadata into the current input context.

    This is used by retained gesture transactions to expose relationship fields
    such as ``commit_input_id`` and counts that only become known after the
    initial ``input_received`` event.  It intentionally does not emit a phase by
    itself, so it is safe to call frequently when UX tracing is disabled.
    """

    context = current_ux_input()
    if context is None or not metadata:
        return
    for key, value in _json_safe(metadata).items():
        context.metadata[str(key)] = value


def ux_input_user_wait_start(reason: str = "", **metadata: Any) -> None:
    """Start an interval that is user wait, not application processing latency."""

    context = current_ux_input()
    if context is None:
        return
    now_ms = _perf_counter_ms()
    if context.user_wait_start_ms is None:
        context.user_wait_start_ms = now_ms
        context.user_wait_reason = str(reason or metadata.get("reason") or "user_wait")
    context.excluded_from_latency_ranking = True
    if not context.exclusion_reason:
        context.exclusion_reason = str(reason or "user_wait")
    ux_input_phase("user_wait_start", reason=reason, **metadata)


def ux_input_user_wait_end(reason: str = "", **metadata: Any) -> None:
    """End the current user-wait interval and accumulate excluded time."""

    context = current_ux_input()
    if context is None:
        return
    now_ms = _perf_counter_ms()
    if context.user_wait_start_ms is not None:
        context.excluded_user_wait_ms += max(0.0, now_ms - context.user_wait_start_ms)
        context.user_wait_start_ms = None
    ux_input_phase("user_wait_end", reason=reason or context.user_wait_reason, **metadata)


def ux_input_accepted(**metadata: Any) -> None:
    ux_input_phase("input_accepted", **metadata)


def ux_input_first_feedback(**metadata: Any) -> None:
    ux_input_phase("first_feedback", **metadata)


def ux_input_state_commit(**metadata: Any) -> None:
    context = current_ux_input()
    if context is not None:
        context.final_committed_count += 1
    ux_input_phase("state_commit", **metadata)


def ux_input_visual_commit_requested(**metadata: Any) -> None:
    context = current_ux_input()
    if context is not None:
        context.visual_commit_pending_count += 1
    ux_input_phase("visual_commit_requested", **metadata)


def ux_input_visual_commit_done(**metadata: Any) -> None:
    context = current_ux_input()
    if context is not None:
        reason, age_ms = _visual_commit_stale_reason(context)
        if reason:
            _mark_stale_visual_commit(context, reason, age_ms, **metadata)
            return
        if context.visual_commit_pending_count > 0:
            context.visual_commit_pending_count -= 1
    ux_input_phase("visual_commit_done", **metadata)


def ux_input_settled(**metadata: Any) -> None:
    context = current_ux_input()
    if context is not None:
        if context.settled or "settled" in context.phase_times:
            return
        context.settled = True
        _unregister_input_context(context)
    ux_input_phase("settled", **metadata)


def ux_input_coalesced(count: int = 1, **metadata: Any) -> None:
    context = current_ux_input()
    if context is None:
        return
    context.coalesced_input_count += max(0, int(count))
    ux_input_phase("coalesced", count=int(count), **metadata)


def ux_input_dropped(count: int = 1, reason: str = "", **metadata: Any) -> None:
    context = current_ux_input()
    if context is None:
        return
    context.dropped_input_count += max(0, int(count))
    ux_input_phase("dropped", count=int(count), reason=reason, **metadata)


def ux_input_stale_commit(reason: str = "", **metadata: Any) -> None:
    context = current_ux_input()
    if context is None:
        return
    context.stale_visual_commit_count += 1
    ux_input_phase("stale_commit", reason=reason, **metadata)


def ux_input_blocked(reason: str = "", **metadata: Any) -> None:
    context = current_ux_input()
    if context is None:
        return
    context.blocked_input_event_count += 1
    if "lazy" in str(reason or metadata.get("reason") or "").lower():
        try:
            context.metadata["lazy_resolve_count"] = int(context.metadata.get("lazy_resolve_count") or 0) + 1
        except Exception:
            context.metadata["lazy_resolve_count"] = 1
    ux_input_phase("blocked", reason=reason, **metadata)


def ux_input_backlog_depth(depth: int, queue: str = "", **metadata: Any) -> None:
    context = current_ux_input()
    if context is None:
        return
    safe_depth = max(0, int(depth))
    context.max_backlog_depth = max(context.max_backlog_depth, safe_depth)
    ux_input_phase("backlog", depth=safe_depth, queue=queue, **metadata)


def ux_responsiveness_trace_paths() -> Dict[str, str]:
    trace = _get_trace()
    return trace.paths() if trace is not None else {}


def flush_ux_responsiveness_summary() -> Dict[str, Any]:
    trace = _get_trace()
    if trace is None:
        return {}
    trace.flush_summary_json()
    try:
        return json.loads(trace.summary_json.read_text(encoding="utf-8"))
    except Exception:
        return {}


def reset_ux_responsiveness_for_tests() -> None:
    global _GLOBAL_TRACE, _INPUT_COUNTER
    with _GLOBAL_LOCK:
        if _GLOBAL_TRACE is not None:
            _GLOBAL_TRACE.close()
        _GLOBAL_TRACE = None
    stack = getattr(_INPUT_LOCAL, "stack", None)
    if stack is not None:
        stack.clear()
    with _INPUT_CONTEXTS_LOCK:
        _INPUT_CONTEXTS.clear()
    with _INPUT_COUNTER_LOCK:
        _INPUT_COUNTER = 0
