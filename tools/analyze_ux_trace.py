from __future__ import annotations

import argparse
import csv
import json
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from tools.analyze_perf_trace import SpanStats, TraceEvent, analyze_events, load_trace_events


@dataclass
class UxCategory:
    key: str
    title: str
    version_hint: str
    total_ms: float = 0.0
    max_ms: float = 0.0
    count: int = 0
    spans: set[str] = field(default_factory=set)

    def add(self, span_name: str, duration_ms: float) -> None:
        self.total_ms += float(duration_ms)
        self.max_ms = max(self.max_ms, float(duration_ms))
        self.count += 1
        self.spans.add(span_name)


_CATEGORIES = {
    "file_load": UxCategory(
        "file_load",
        "ファイル読み込みとdocument/molecule変換",
        "1.1.117",
    ),
    "display_switch": UxCategory(
        "display_switch",
        "ツリー選択・構造切替・set_molecule",
        "1.1.118",
    ),
    "rendering": UxCategory(
        "rendering",
        "VTK scene更新・描画・render",
        "1.1.119",
        "1.1.120",
    ),
    "side_text": UxCategory(
        "side_text",
        "side text / summary / coordinate更新",
        "1.1.120",
    ),
    "builder_edit": UxCategory(
        "builder_edit",
        "builder / live edit / fragment attach",
        "1.1.121",
    ),
    "qt_event": UxCategory(
        "qt_event",
        "Qt UI event handlerの遅延",
        "1.1.122",
    ),
    "parser_volume": UxCategory(
        "parser_volume",
        "Gaussian/FCHK/CIF/cube等のparser・volume処理",
        "1.1.123",
    ),
}



@dataclass(frozen=True)
class ResponsivenessEvent:
    index: int
    phase: str
    input_id: str
    input_type: str
    input_category: str
    input_name: str
    burst_id: str
    elapsed_ms: float
    metadata: dict


def _find_responsiveness_jsonl(root: Path) -> Path | None:
    if root.is_file() and root.name == "responsiveness_events.jsonl":
        return root
    if root.is_dir():
        direct = root / "responsiveness_events.jsonl"
        if direct.is_file():
            return direct
        matches = sorted(root.rglob("responsiveness_events.jsonl"))
        if matches:
            return matches[0]
    return None


def load_responsiveness_events(source: str | Path) -> list[ResponsivenessEvent]:
    path = Path(source).expanduser()
    if path.is_file() and path.suffix.lower() == ".zip":
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(path) as zf:
                zf.extractall(tmp)
            found = _find_responsiveness_jsonl(Path(tmp))
            if found is None:
                return []
            return _load_responsiveness_jsonl(found)
    found = _find_responsiveness_jsonl(path)
    if found is None:
        return []
    return _load_responsiveness_jsonl(found)


def _load_responsiveness_jsonl(path: Path) -> list[ResponsivenessEvent]:
    rows: list[ResponsivenessEvent] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        rows.append(
            ResponsivenessEvent(
                index=int(payload.get("index") or len(rows) + 1),
                phase=str(payload.get("phase") or ""),
                input_id=str(payload.get("input_id") or ""),
                input_type=str(payload.get("input_type") or ""),
                input_category=str(payload.get("input_category") or (payload.get("metadata") or {}).get("input_category") or "legacy"),
                input_name=str(payload.get("input_name") or ""),
                burst_id=str(payload.get("burst_id") or ""),
                elapsed_ms=float(payload.get("elapsed_ms") or 0.0),
                metadata=dict(payload.get("metadata") or {}),
            )
        )
    return rows


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    idx = int(round(float(fraction) * (len(ordered) - 1)))
    idx = max(0, min(len(ordered) - 1, idx))
    return ordered[idx]



def _phase_elapsed_map(events: Iterable[ResponsivenessEvent]) -> dict[str, dict[str, float]]:
    by_input: dict[str, dict[str, float]] = {}
    for event in events:
        by_input.setdefault(event.input_id, {})[event.phase] = float(event.elapsed_ms)
    return by_input


def _infer_input_category(input_type: str, metadata: dict | None = None) -> str:
    explicit = str((metadata or {}).get("input_category") or "").strip()
    if explicit and explicit != "legacy":
        return explicit
    lowered = str(input_type or "").lower()
    if lowered in {"file_dialog_open", "modal_dialog_wait", "context_menu_user_wait", "menu_popup_user_wait"} or any(
        token in lowered for token in ("dialog", "context_menu", "menu_popup", "user_wait")
    ):
        return "user_wait"
    if any(token in lowered for token in ("worker", "background", "prefetch", "parser")):
        return "background"
    if "final_commit" in lowered or "release_commit" in lowered:
        return "commit_after_burst"
    if lowered in {"viewport_drag", "viewport_wheel", "tree_navigation", "tree_key_repeat_burst"} or any(
        token in lowered for token in ("drag", "wheel", "key_repeat", "burst", "continuous")
    ):
        return "continuous"
    return "discrete"


def _float_or_none(value: object) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)  # type: ignore[arg-type]
    except Exception:
        return None


def _boolish(value: object) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _format_ms(value: object) -> str:
    parsed = _float_or_none(value)
    return "" if parsed is None else f"{parsed:.3f}"


def _event_rows_by_input(events: list[ResponsivenessEvent]) -> dict[str, list[ResponsivenessEvent]]:
    by_input: dict[str, list[ResponsivenessEvent]] = {}
    for event in events:
        if event.input_id:
            by_input.setdefault(event.input_id, []).append(event)
    return by_input


def responsiveness_input_summaries(events: list[ResponsivenessEvent]) -> list[dict[str, object]]:
    by_input = _event_rows_by_input(events)
    summaries: list[dict[str, object]] = []
    for input_id, rows in sorted(by_input.items(), key=lambda item: min(row.index for row in item[1])):
        rows = sorted(rows, key=lambda row: row.index)
        phases = {row.phase: row.elapsed_ms for row in rows}
        first = rows[0]
        last_metadata = dict(rows[-1].metadata or {})
        first_metadata = dict(first.metadata or {})
        metadata = dict(first_metadata)
        metadata.update(last_metadata)
        input_types = {row.input_type for row in rows if row.input_type}
        operation_ids = {str(row.metadata.get("operation_id") or "") for row in rows if row.metadata.get("operation_id")}
        operation_names = {str(row.metadata.get("operation_name") or "") for row in rows if row.metadata.get("operation_name")}
        categories = {row.input_category for row in rows if row.input_category and row.input_category != "legacy"}
        input_category = next(iter(categories)) if len(categories) == 1 else _infer_input_category(first.input_type, metadata)
        blocked = sum(1 for row in rows if row.phase == "blocked")
        stale = sum(1 for row in rows if row.phase == "stale_commit")
        coalesced = sum(int(row.metadata.get("count") or 1) for row in rows if row.phase == "coalesced")
        dropped = sum(int(row.metadata.get("count") or 1) for row in rows if row.phase == "dropped")
        backlog = max([int(row.metadata.get("depth") or 0) for row in rows if row.phase == "backlog"] or [0])
        user_wait_start = [row.elapsed_ms for row in rows if row.phase == "user_wait_start"]
        user_wait_end = [row.elapsed_ms for row in rows if row.phase == "user_wait_end"]
        excluded_user_wait_ms = float(metadata.get("excluded_user_wait_ms") or 0.0)
        for start_ms, end_ms in zip(user_wait_start, user_wait_end):
            excluded_user_wait_ms += max(0.0, float(end_ms) - float(start_ms))
        visual_done = [row.elapsed_ms for row in rows if row.phase == "visual_commit_done"]
        visual_requested = [row.elapsed_ms for row in rows if row.phase == "visual_commit_requested"]
        frame_gaps = [max(0.0, visual_done[idx] - visual_done[idx - 1]) for idx in range(1, len(visual_done))]
        frame_latencies = [max(0.0, done - visual_requested[idx]) for idx, done in enumerate(visual_done[: len(visual_requested)])]
        excluded = _boolish(metadata.get("excluded_from_latency_ranking")) or input_category == "user_wait" or excluded_user_wait_ms > 0.0
        effective_latency = _float_or_none(metadata.get("effective_latency_ms"))
        if effective_latency is None:
            raw_end = phases.get("settled") or phases.get("visual_commit_done") or phases.get("state_commit")
            if raw_end is not None:
                effective_latency = max(0.0, float(raw_end) - excluded_user_wait_ms)
        lazy_resolve_count = max(
            [int(metadata.get("lazy_resolve_count") or 0)]
            + [
                sum(
                    1
                    for row in rows
                    if row.phase == "blocked"
                    and "lazy" in str(row.metadata.get("reason") or row.metadata.get("blocked_reason") or "").lower()
                )
            ]
        )
        cif_lazy_cache_hit = any(
            _boolish(row.metadata.get("cif_lazy_block_cache_hit"))
            or _boolish(row.metadata.get("cif_lazy_block_display_cache_hit"))
            for row in rows
        )
        warnings: list[str] = []
        if len(input_types) > 1:
            warnings.append("mixed_input_type_for_input_id")
        if len(operation_ids) > 1 or len(operation_names) > 1:
            warnings.append("mixed_operation_for_input_id")
        if "visual_commit_requested" in phases and "visual_commit_done" not in phases:
            warnings.append("missing_visual_commit_done")
        if "first_feedback" not in phases:
            warnings.append("missing_first_feedback")
        metadata_warnings = metadata.get("measurement_warnings")
        if isinstance(metadata_warnings, list):
            warnings.extend(str(item) for item in metadata_warnings if str(item))
        elif metadata_warnings:
            warnings.append(str(metadata_warnings))
        tree_keypress_count = int(metadata.get("tree_keypress_count") or metadata.get("key_count") or 0)
        final_commit_latency = _float_or_none(metadata.get("final_commit_latency_ms"))
        if final_commit_latency is None and input_category == "commit_after_burst":
            final_commit_latency = phases.get("state_commit") or phases.get("visual_commit_done") or phases.get("settled")
        summaries.append(
            {
                "input_id": input_id,
                "input_type": first.input_type,
                "input_category": input_category,
                "input_subtype": str(metadata.get("input_subtype") or ""),
                "input_name": first.input_name,
                "burst_id": first.burst_id or str(metadata.get("burst_id") or metadata.get("input_burst_id") or ""),
                "gesture_id": str(metadata.get("gesture_id") or ""),
                "interaction_id": str(metadata.get("interaction_id") or ""),
                "parent_input_id": str(metadata.get("parent_input_id") or ""),
                "commit_input_id": str(metadata.get("commit_input_id") or ""),
                "operation_name": str(metadata.get("operation_name") or ""),
                "action_name": str(metadata.get("action_name") or ""),
                "action_text": str(metadata.get("action_text") or ""),
                "receiver_name": str(metadata.get("receiver_name") or ""),
                "receiver_parent_name": str(metadata.get("receiver_parent_name") or ""),
                "workflow_tool_button": _boolish(metadata.get("workflow_tool_button")),
                "modal_launch_candidate": _boolish(metadata.get("modal_launch_candidate")),
                "retired_workflow_receiver": _boolish(metadata.get("retired_workflow_receiver")),
                "input_to_first_feedback_ms": phases.get("first_feedback"),
                "input_to_state_commit_ms": phases.get("state_commit"),
                "input_to_visual_commit_ms": phases.get("visual_commit_done"),
                "input_to_settled_ms": phases.get("settled"),
                "effective_latency_ms": effective_latency,
                "excluded_from_latency_ranking": excluded,
                "exclusion_reason": str(metadata.get("exclusion_reason") or ("user_wait" if excluded and input_category == "user_wait" else "")),
                "excluded_user_wait_ms": excluded_user_wait_ms,
                "gesture_duration_ms": phases.get("settled") if input_category == "continuous" else None,
                "frame_visual_commit_p50_ms": _percentile(frame_latencies, 0.50) if frame_latencies else None,
                "frame_visual_commit_p95_ms": _percentile(frame_latencies, 0.95) if frame_latencies else None,
                "frame_visual_commit_max_ms": max(frame_latencies) if frame_latencies else None,
                "max_frame_gap_ms": max(frame_gaps) if frame_gaps else None,
                "missed_frame_count_33ms": sum(1 for gap in frame_gaps if gap > 33.0),
                "missed_frame_count_50ms": sum(1 for gap in frame_gaps if gap > 50.0),
                "blocked_input_event_count": blocked,
                "final_committed_count": sum(1 for row in rows if row.phase == "state_commit"),
                "tree_keypress_count": tree_keypress_count,
                "final_commit_latency_ms": final_commit_latency,
                "lazy_resolve_count": lazy_resolve_count,
                "cif_lazy_block_cache_hit": cif_lazy_cache_hit,
                "stale_visual_commit_count": stale,
                "coalesced_input_count": coalesced,
                "dropped_input_count": dropped,
                "max_backlog_depth": backlog,
                "measurement_warnings": warnings,
                "event_count": len(rows),
            }
        )
    return summaries


def responsiveness_type_stats(events: list[ResponsivenessEvent]) -> list[dict[str, object]]:
    summaries = responsiveness_input_summaries(events)
    by_key: dict[tuple[str, str], list[dict[str, object]]] = {}
    for row in summaries:
        by_key.setdefault((str(row.get("input_category") or "legacy"), str(row.get("input_type") or "")), []).append(row)
    stats: list[dict[str, object]] = []
    for (input_category, input_type), rows in sorted(by_key.items()):
        first = [float(row["input_to_first_feedback_ms"]) for row in rows if row.get("input_to_first_feedback_ms") is not None]
        visual = [float(row["input_to_visual_commit_ms"]) for row in rows if row.get("input_to_visual_commit_ms") is not None]
        settled = [float(row["input_to_settled_ms"]) for row in rows if row.get("input_to_settled_ms") is not None]
        effective = [float(row["effective_latency_ms"]) for row in rows if row.get("effective_latency_ms") is not None and not row.get("excluded_from_latency_ranking")]
        frame_p95 = [float(row["frame_visual_commit_p95_ms"]) for row in rows if row.get("frame_visual_commit_p95_ms") is not None]
        frame_gap = [float(row["max_frame_gap_ms"]) for row in rows if row.get("max_frame_gap_ms") is not None]
        stats.append(
            {
                "input_category": input_category,
                "input_type": input_type,
                "count": len(rows),
                "first_feedback_p50": _percentile(first, 0.50),
                "first_feedback_p95": _percentile(first, 0.95),
                "visual_commit_p50": _percentile(visual, 0.50),
                "visual_commit_p95": _percentile(visual, 0.95),
                "settled_p95": _percentile(settled, 0.95),
                "effective_latency_p95": _percentile(effective, 0.95),
                "frame_visual_commit_p95": _percentile(frame_p95, 0.95),
                "max_frame_gap_ms": max(frame_gap) if frame_gap else 0.0,
                "blocked_input_event_count": sum(int(row.get("blocked_input_event_count") or 0) for row in rows),
                "stale_visual_commit_count": sum(int(row.get("stale_visual_commit_count") or 0) for row in rows),
                "coalesced_input_count": sum(int(row.get("coalesced_input_count") or 0) for row in rows),
                "dropped_input_count": sum(int(row.get("dropped_input_count") or 0) for row in rows),
                "excluded_count": sum(1 for row in rows if row.get("excluded_from_latency_ranking")),
                "excluded_user_wait_ms": sum(float(row.get("excluded_user_wait_ms") or 0.0) for row in rows),
                "max_backlog_depth": max([int(row.get("max_backlog_depth") or 0) for row in rows] or [0]),
            }
        )
    return stats


def measurement_quality_details(events: list[ResponsivenessEvent]) -> dict[str, object]:
    """Return analyzer v3 trace-quality counters used by reports/checkers.

    The counters describe instrumentation health only.  They must not be
    interpreted as UX regressions by themselves.
    """

    summaries = responsiveness_input_summaries(events)
    missing_visual_rows = [
        row
        for row in summaries
        if row.get("input_to_visual_commit_ms") is None and row.get("input_category") not in {"user_wait", "background"}
    ]
    missing_first_rows = [row for row in summaries if row.get("input_to_first_feedback_ms") is None]
    measurement_warning_rows = [row for row in summaries if row.get("measurement_warnings")]
    mixed_input_id_rows = [
        row
        for row in summaries
        if any("mixed_" in str(item) for item in (row.get("measurement_warnings") or []))
    ]
    continuous_rows = [row for row in summaries if row.get("input_category") == "continuous"]
    continuous_without_frame_rows = [
        row
        for row in continuous_rows
        if row.get("input_to_settled_ms") is not None and row.get("max_frame_gap_ms") in (None, "")
    ]
    user_wait_rows = [row for row in summaries if row.get("input_category") == "user_wait"]
    user_wait_not_excluded_rows = [row for row in user_wait_rows if not row.get("excluded_from_latency_ranking")]
    raw_user_wait_inputs: dict[str, list[ResponsivenessEvent]] = {}
    for event in events:
        if event.input_category == "user_wait" or any(token in event.input_type.lower() for token in ("modal", "context_menu", "menu_popup", "user_wait")):
            raw_user_wait_inputs.setdefault(event.input_id, []).append(event)
    raw_user_wait_not_excluded = 0
    for rows in raw_user_wait_inputs.values():
        has_excluded_phase = any(row.phase == "excluded" for row in rows)
        has_excluded_metadata = any(_boolish(row.metadata.get("excluded_from_latency_ranking")) for row in rows)
        if not has_excluded_phase and not has_excluded_metadata:
            raw_user_wait_not_excluded += 1
    orphan_visual = sum(1 for event in events if event.phase == "visual_commit_done" and not event.input_id)
    excluded_rows = [row for row in summaries if row.get("excluded_from_latency_ranking")]
    stale_rows = [row for row in summaries if int(row.get("stale_visual_commit_count") or 0) > 0]
    stale_event_count = sum(1 for event in events if event.phase == "stale_commit")
    return {
        "event_count": len(events),
        "transaction_count": len(summaries),
        "missing_visual_commit_done_count": len(missing_visual_rows),
        "missing_visual_commit_done_ratio": len(missing_visual_rows) / max(1, len(summaries)),
        "missing_first_feedback_count": len(missing_first_rows),
        "measurement_warning_count": len(measurement_warning_rows),
        "mixed_input_id_operation_count": len(mixed_input_id_rows),
        "continuous_transaction_count": len(continuous_rows),
        "continuous_without_frame_pacing_count": len(continuous_without_frame_rows),
        "user_wait_transaction_count": len(user_wait_rows),
        "user_wait_not_excluded_count": max(len(user_wait_not_excluded_rows), raw_user_wait_not_excluded),
        "orphan_visual_commit_done_count": orphan_visual,
        "stale_visual_commit_transaction_count": len(stale_rows),
        "stale_visual_commit_event_count": stale_event_count,
        "excluded_transaction_count": len(excluded_rows),
        "excluded_user_wait_ms": sum(float(row.get("excluded_user_wait_ms") or 0.0) for row in summaries),
        "category_counts": {
            category: sum(1 for row in summaries if row.get("input_category") == category)
            for category in sorted({str(row.get("input_category") or "legacy") for row in summaries})
        },
    }


def measurement_quality_warnings(events: list[ResponsivenessEvent]) -> list[str]:
    details = measurement_quality_details(events)
    warnings: list[str] = []
    if not events:
        return ["no responsiveness events"]
    if int(details["transaction_count"]) <= 0:
        return ["no input transactions"]
    missing_visual = int(details["missing_visual_commit_done_count"])
    transaction_count = int(details["transaction_count"])
    ratio = float(details["missing_visual_commit_done_ratio"])
    if ratio > 0.50:
        warnings.append(f"too many missing visual_commit_done transactions: {missing_visual}/{transaction_count}")
    mixed = int(details["mixed_input_id_operation_count"])
    if mixed:
        warnings.append(f"mixed input_id operation warnings: {mixed}")
    measurement_warnings = int(details["measurement_warning_count"])
    if measurement_warnings and measurement_warnings != mixed:
        warnings.append(f"transactions with measurement warnings: {measurement_warnings}")
    continuous_bad = int(details["continuous_without_frame_pacing_count"])
    if continuous_bad:
        warnings.append(f"continuous input ranked by settled risk: {continuous_bad} continuous transactions without frame pacing data")
    user_wait_not_excluded = int(details["user_wait_not_excluded_count"])
    if user_wait_not_excluded:
        warnings.append(f"modal wait not excluded: {user_wait_not_excluded} user-wait transactions not excluded")
    orphan_visual = int(details["orphan_visual_commit_done_count"])
    if orphan_visual:
        warnings.append(f"orphan render visual_commit_done events: {orphan_visual}")
    stale_events = int(details.get("stale_visual_commit_event_count") or 0)
    if stale_events:
        warnings.append(f"stale visual commits isolated from latency ranking: {stale_events}")
    return warnings


def trace_quality_score(events: list[ResponsivenessEvent]) -> int:
    summaries = responsiveness_input_summaries(events)
    if not events or not summaries:
        return 0
    score = 100
    warnings = measurement_quality_warnings(events)
    score -= min(60, len(warnings) * 10)
    missing_first = sum(1 for row in summaries if row.get("input_to_first_feedback_ms") is None)
    score -= min(20, int(20 * missing_first / max(1, len(summaries))))
    return max(0, min(100, score))


_SEMANTIC_CHANGE_SUBTYPES = {"currentChanged", "currentIndexChanged", "toggled"}
_SEMANTIC_CHANGE_INPUT_TYPES = {"tab_switch", "tool_combo_change", "tool_toggle_change", "crystal_overlay_toggle_change"}


def semantic_change_summaries(events: list[ResponsivenessEvent]) -> list[dict[str, object]]:
    """Return transactions rooted in semantic value-change signals.

    Raw Qt pointer events can still appear in legacy traces, but 1.1.138 traces
    should primarily contain these rows for tab/combo/toggle state changes.
    """

    rows = []
    for row in responsiveness_input_summaries(events):
        input_type = str(row.get("input_type") or "")
        input_subtype = str(row.get("input_subtype") or "")
        if input_type in _SEMANTIC_CHANGE_INPUT_TYPES or input_subtype in _SEMANTIC_CHANGE_SUBTYPES:
            rows.append(row)
    return rows


def tool_button_launch_summaries(events: list[ResponsivenessEvent]) -> list[dict[str, object]]:
    """Return 1.1.148 tool/workflow button launch rows.

    The important fields are the semantic action name and the split between
    launch/effective latency and user-wait intervals.  This table makes
    workflow QToolButton/QPushButton rows diagnosable without relying on empty
    Qt receiver names or raw MouseButtonRelease labels.
    """

    rows: list[dict[str, object]] = []
    for row in responsiveness_input_summaries(events):
        if str(row.get("input_type") or "") not in {"tool_button_click", "tool_button_modal_launch"}:
            continue
        rows.append(
            {
                "input_id": row.get("input_id", ""),
                "input_name": row.get("input_name", ""),
                "action_name": row.get("action_name") or row.get("input_name") or row.get("receiver_name") or "",
                "action_text": row.get("action_text", ""),
                "workflow_tool_button": bool(row.get("workflow_tool_button")),
                "modal_launch_candidate": bool(row.get("modal_launch_candidate")),
                "retired_workflow_receiver": bool(row.get("retired_workflow_receiver")),
                "receiver_name": row.get("receiver_name", ""),
                "parent": row.get("receiver_parent_name", ""),
                "first_feedback_ms": row.get("input_to_first_feedback_ms"),
                "effective_latency_ms": row.get("effective_latency_ms"),
                "excluded_user_wait_ms": row.get("excluded_user_wait_ms"),
                "excluded": bool(row.get("excluded_from_latency_ranking")),
                "reason": row.get("exclusion_reason", ""),
            }
        )
    return rows


def tree_burst_summaries(events: list[ResponsivenessEvent]) -> list[dict[str, object]]:
    """Aggregate tree key-repeat measurement rows by ``burst_id``.

    A 1.1.137 trace intentionally creates at least two transactions for a
    keyboard-repeat operation: the continuous ``tree_navigation`` burst and a
    ``tree_navigation_final_commit`` transaction.  This helper reconstructs the
    relationship so reports can show keypress/coalescing counts and final commit
    latency on one line without merging independent input ids.
    """

    summaries = responsiveness_input_summaries(events)
    grouped: dict[str, list[dict[str, object]]] = {}
    for row in summaries:
        burst_id = str(row.get("burst_id") or "")
        if not burst_id and str(row.get("input_type") or "") in {"tree_navigation", "tree_key_repeat_burst", "tree_navigation_final_commit"}:
            burst_id = str(row.get("gesture_id") or row.get("input_id") or "")
        if not burst_id:
            continue
        if not (burst_id.startswith("tree_burst_") or str(row.get("input_type") or "") in {"tree_navigation", "tree_key_repeat_burst", "tree_navigation_final_commit"}):
            continue
        grouped.setdefault(burst_id, []).append(row)

    rows_out: list[dict[str, object]] = []
    for burst_id, rows in sorted(grouped.items()):
        burst_rows = [row for row in rows if str(row.get("input_category") or "") == "continuous"]
        commit_rows = [row for row in rows if str(row.get("input_category") or "") == "commit_after_burst"]
        keypress_count = max([int(row.get("tree_keypress_count") or 0) for row in rows] or [0])
        if keypress_count <= 0 and burst_rows:
            keypress_count = max(1, sum(int(row.get("coalesced_input_count") or 0) for row in burst_rows) + 1)
        final_commit_latency = max([float(row.get("final_commit_latency_ms") or 0.0) for row in commit_rows] or [0.0])
        commit_ids = [str(row.get("input_id") or "") for row in commit_rows if row.get("input_id")]
        parent_ids = [str(row.get("parent_input_id") or "") for row in commit_rows if row.get("parent_input_id")]
        warnings = []
        for row in rows:
            warnings.extend(str(item) for item in (row.get("measurement_warnings") or []) if str(item))
        rows_out.append(
            {
                "burst_id": burst_id,
                "burst_input_id": str(burst_rows[0].get("input_id") or "") if burst_rows else "",
                "commit_input_id": ",".join(commit_ids),
                "parent_input_id": ",".join(parent_ids),
                "keypress_count": keypress_count,
                "coalesced_input_count": sum(int(row.get("coalesced_input_count") or 0) for row in rows),
                "dropped_input_count": sum(int(row.get("dropped_input_count") or 0) for row in rows),
                "stale_visual_commit_count": sum(int(row.get("stale_visual_commit_count") or 0) for row in rows),
                "final_commit_count": len(commit_rows),
                "final_commit_latency_ms": final_commit_latency,
                "blocked_during_burst": sum(int(row.get("blocked_input_event_count") or 0) for row in burst_rows),
                "blocked_during_commit": sum(int(row.get("blocked_input_event_count") or 0) for row in commit_rows),
                "lazy_resolve_during_burst": sum(int(row.get("lazy_resolve_count") or 0) for row in burst_rows),
                "lazy_resolve_during_commit": sum(int(row.get("lazy_resolve_count") or 0) for row in commit_rows),
                "cif_lazy_cache_hit_during_commit": any(bool(row.get("cif_lazy_block_cache_hit")) for row in commit_rows),
                "warnings": sorted(set(warnings)),
            }
        )
    return rows_out



def file_open_staging_summaries(events: list[ResponsivenessEvent]) -> list[dict[str, object]]:
    """Summarize 1.1.143 file-open staging transactions.

    The main loader callback may have a parent ``file_open_async_result`` row and
    a child ``file_open_first_structure_visible`` row.  Report them together so
    traces show whether first visible happens before remaining tree and side UI
    work completes.
    """

    summaries = responsiveness_input_summaries(events)
    by_input = {str(row.get("input_id") or ""): row for row in summaries}
    event_rows = _event_rows_by_input(events)
    rows_out: list[dict[str, object]] = []
    parents = [row for row in summaries if str(row.get("input_type") or "") in {"file_open_async_result", "file_open_load"}]
    for parent in parents:
        parent_id = str(parent.get("input_id") or "")
        first_rows = [
            row
            for row in summaries
            if str(row.get("input_type") or "") == "file_open_first_structure_visible"
            and str(row.get("parent_input_id") or "") == parent_id
        ]
        parent_events = event_rows.get(parent_id, [])
        first_visible_event_ms = None
        post_ui_complete_ms = None
        full_tree_complete_ms = None
        root_added_ms = None
        for event in parent_events:
            surface = str((event.metadata or {}).get("surface") or "")
            if surface == "file_tree_root_added" and root_added_ms is None:
                root_added_ms = float(event.elapsed_ms)
            elif surface == "file_open_first_structure_visible_linked" and first_visible_event_ms is None:
                first_visible_event_ms = float(event.elapsed_ms)
            elif surface == "file_open_post_first_visible_ui_complete":
                post_ui_complete_ms = float(event.elapsed_ms)
            elif surface in {"file_tree_population_complete", "file_open_full_tree_population_synchronous"}:
                full_tree_complete_ms = float(event.elapsed_ms)
        first_row = first_rows[0] if first_rows else None
        first_visible_ms = None
        if first_row is not None:
            first_visible_ms = (
                _float_or_none(first_row.get("input_to_visual_commit_ms"))
                or _float_or_none(first_row.get("input_to_state_commit_ms"))
                or _float_or_none(first_row.get("effective_latency_ms"))
            )
        if first_visible_ms is None:
            first_visible_ms = first_visible_event_ms
        rows_out.append(
            {
                "parent_input_id": parent_id,
                "input_type": parent.get("input_type"),
                "input_name": parent.get("input_name"),
                "root_added_ms": root_added_ms,
                "first_visible_input_id": str(first_row.get("input_id") or "") if first_row else "",
                "first_structure_visible_ms": first_visible_ms,
                "post_first_visible_ui_complete_ms": post_ui_complete_ms,
                "full_tree_population_complete_ms": full_tree_complete_ms,
                "parent_effective_latency_ms": parent.get("effective_latency_ms"),
                "parent_visual_commit_ms": parent.get("input_to_visual_commit_ms"),
                "warnings": list(parent.get("measurement_warnings") or []),
            }
        )
    return rows_out

def render_responsiveness_report(events: list[ResponsivenessEvent], *, top: int = 25) -> str:
    lines: list[str] = []
    summaries = responsiveness_input_summaries(events)
    lines.append("## Input responsiveness transactions v3")
    lines.append("")
    if not events:
        lines.append("No responsiveness_events.jsonl file was found. Enable MOLEVIA_UX_TRACE=1 and run a build that emits UX input transactions.")
        lines.append("")
        return "\n".join(lines)
    warnings = measurement_quality_warnings(events)
    details = measurement_quality_details(events)
    lines.append(f"- Responsiveness phase events: {len(events)}")
    lines.append(f"- Input transactions: {len(summaries)}")
    lines.append(f"- Trace quality score: {trace_quality_score(events)}/100")
    lines.append("")
    lines.append("### Measurement quality")
    lines.append("")
    lines.append(f"- Trace quality score: {trace_quality_score(events)}/100")
    lines.append(f"- Missing visual_commit_done candidates: {details.get('missing_visual_commit_done_count', 0)}")
    lines.append(f"- Missing first_feedback candidates: {details.get('missing_first_feedback_count', 0)}")
    lines.append(f"- Mixed input_id/operation warnings: {details.get('mixed_input_id_operation_count', 0)}")
    lines.append(f"- User-wait transactions not excluded: {details.get('user_wait_not_excluded_count', 0)}")
    lines.append(f"- Continuous transactions without frame pacing: {details.get('continuous_without_frame_pacing_count', 0)}")
    lines.append(f"- Orphan visual_commit_done events: {details.get('orphan_visual_commit_done_count', 0)}")
    lines.append(f"- Stale visual commits isolated: {details.get('stale_visual_commit_event_count', 0)}")
    if warnings:
        for warning in warnings:
            lines.append(f"- WARNING: {warning}")
    else:
        lines.append("- No major measurement quality warnings detected.")
    lines.append("")
    lines.append("### Missing or incomplete transactions")
    lines.append("")
    incomplete_rows = [row for row in summaries if row.get('measurement_warnings') or (row.get('input_to_visual_commit_ms') is None and row.get('input_category') not in {'user_wait', 'background'})]
    if not incomplete_rows:
        lines.append("No missing or incomplete transaction warnings were recorded.")
    else:
        lines.append("| input | category | first feedback | visual commit | settled | warnings |")
        lines.append("|---|---|---:|---:|---:|---|")
        for row in incomplete_rows[:top]:
            warnings_text = ", ".join(str(item) for item in (row.get('measurement_warnings') or []) if str(item))
            label = f"{row.get('input_type', '')}:{row.get('input_name', '')}"
            lines.append(
                f"| `{label}` | `{row.get('input_category', '')}` | {_format_ms(row.get('input_to_first_feedback_ms'))} | "
                f"{_format_ms(row.get('input_to_visual_commit_ms'))} | {_format_ms(row.get('input_to_settled_ms'))} | `{warnings_text}` |"
            )
    lines.append("")
    lines.append("### Latency by input type")
    lines.append("")
    lines.append("Compatibility alias for pre-1.1.135 reports; v3 separates discrete and continuous inputs below.")
    lines.append("")
    lines.append("### Discrete input latency")
    lines.append("")
    discrete_rows = [row for row in responsiveness_type_stats(events) if row["input_category"] in {"discrete", "commit_after_burst"}]
    if not discrete_rows:
        lines.append("No discrete input transactions were recorded.")
    else:
        lines.append("| category | input type | count | first feedback p95 | visual commit p95 | effective p95 | blocked | excluded | max backlog |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
        for row in sorted(discrete_rows, key=lambda item: float(item["effective_latency_p95"]), reverse=True):
            lines.append(
                f"| `{row['input_category']}` | `{row['input_type']}` | {row['count']} | {row['first_feedback_p95']:.3f} | "
                f"{row['visual_commit_p95']:.3f} | {row['effective_latency_p95']:.3f} | {row['blocked_input_event_count']} | "
                f"{row['excluded_count']} | {row['max_backlog_depth']} |"
            )
    lines.append("")
    lines.append("### Continuous gesture frame pacing")
    lines.append("")
    continuous_rows = [row for row in responsiveness_type_stats(events) if row["input_category"] == "continuous"]
    if not continuous_rows:
        lines.append("No continuous gesture transactions were recorded.")
    else:
        lines.append("| input type | count | frame visual p95 | max frame gap | missed/coalesced/dropped | visual commit p95 | settled p95 | max backlog |")
        lines.append("|---|---:|---:|---:|---|---:|---:|---:|")
        for row in sorted(continuous_rows, key=lambda item: (float(item["max_frame_gap_ms"]), float(item["frame_visual_commit_p95"])), reverse=True):
            lines.append(
                f"| `{row['input_type']}` | {row['count']} | {row['frame_visual_commit_p95']:.3f} | {row['max_frame_gap_ms']:.3f} | "
                f"{row['coalesced_input_count']}/{row['dropped_input_count']} | {row['visual_commit_p95']:.3f} | {row['settled_p95']:.3f} | {row['max_backlog_depth']} |"
            )
    lines.append("")
    lines.append("### Tree key repeat burst")
    lines.append("")
    tree_rows = tree_burst_summaries(events)
    if not tree_rows:
        lines.append("No tree key repeat bursts were recorded.")
    else:
        lines.append("| burst id | keypresses | coalesced | dropped/stale | final commit count | final commit latency ms | blocked burst/commit | lazy burst/commit | CIF cache hit | commit input id | warnings |")
        lines.append("|---|---:|---:|---|---:|---:|---|---|---:|---|---|")
        for row in tree_rows[:top]:
            warnings_text = ", ".join(row.get("warnings") or [])
            dropped_stale = f"{row.get('dropped_input_count', 0)}/{row.get('stale_visual_commit_count', 0)}"
            blocked = f"{row.get('blocked_during_burst', 0)}/{row.get('blocked_during_commit', 0)}"
            lazy = f"{row.get('lazy_resolve_during_burst', 0)}/{row.get('lazy_resolve_during_commit', 0)}"
            lines.append(
                f"| `{row.get('burst_id', '')}` | {row.get('keypress_count', 0)} | {row.get('coalesced_input_count', 0)} | {dropped_stale} | "
                f"{row.get('final_commit_count', 0)} | {_format_ms(row.get('final_commit_latency_ms'))} | {blocked} | {lazy} | "
                f"{bool(row.get('cif_lazy_cache_hit_during_commit'))} | `{row.get('commit_input_id', '')}` | `{warnings_text}` |"
            )
    lines.append("")
    lines.append("### File open async staging")
    lines.append("")
    file_open_rows = file_open_staging_summaries(events)
    if not file_open_rows:
        lines.append("No file-open staging transactions were recorded.")
    else:
        lines.append("| input | root added ms | first structure visible ms | post UI complete ms | full tree complete ms | parent effective ms | first visible input |")
        lines.append("|---|---:|---:|---:|---:|---:|---|")
        for row in file_open_rows[:top]:
            label = f"{row.get('input_type', '')}:{row.get('input_name', '')}"
            lines.append(
                f"| `{label}` | {_format_ms(row.get('root_added_ms'))} | {_format_ms(row.get('first_structure_visible_ms'))} | "
                f"{_format_ms(row.get('post_first_visible_ui_complete_ms'))} | {_format_ms(row.get('full_tree_population_complete_ms'))} | "
                f"{_format_ms(row.get('parent_effective_latency_ms'))} | `{row.get('first_visible_input_id', '')}` |"
            )
    lines.append("")
    lines.append("### Tool/workflow button launch attribution")
    lines.append("")
    tool_rows = tool_button_launch_summaries(events)
    if not tool_rows:
        lines.append("No tool/workflow button launch transactions were recorded.")
    else:
        lines.append("| action | workflow | modal candidate | first feedback ms | effective ms | excluded wait ms | excluded | retired receiver | reason |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---|")
        for row in tool_rows[:top]:
            lines.append(
                f"| `{row.get('action_name', '')}` | {1 if row.get('workflow_tool_button') else 0} | "
                f"{1 if row.get('modal_launch_candidate') else 0} | {_format_ms(row.get('first_feedback_ms'))} | "
                f"{_format_ms(row.get('effective_latency_ms'))} | {_format_ms(row.get('excluded_user_wait_ms'))} | "
                f"{1 if row.get('excluded') else 0} | {1 if row.get('retired_workflow_receiver') else 0} | `{row.get('reason', '')}` |"
            )
    lines.append("")

    lines.append("### Semantic change transactions")
    lines.append("")
    semantic_rows = semantic_change_summaries(events)
    if not semantic_rows:
        lines.append("No semantic tab/combo/toggle change transactions were recorded.")
    else:
        lines.append("| input type | subtype | input name | first feedback ms | state commit ms | effective ms | excluded |")
        lines.append("|---|---|---|---:|---:|---:|---:|")
        for row in semantic_rows[:top]:
            lines.append(
                f"| `{row.get('input_type', '')}` | `{row.get('input_subtype', '')}` | `{row.get('input_name', '')}` | "
                f"{_format_ms(row.get('input_to_first_feedback_ms'))} | {_format_ms(row.get('input_to_state_commit_ms'))} | "
                f"{_format_ms(row.get('effective_latency_ms'))} | {1 if row.get('excluded_from_latency_ranking') else 0} |"
            )
    lines.append("")
    lines.append("")
    lines.append("### Stale visual commit attribution")
    lines.append("")
    stale_rows = [row for row in summaries if int(row.get("stale_visual_commit_count") or 0) > 0]
    if not stale_rows:
        lines.append("No stale visual commits were isolated.")
    else:
        lines.append("| input | category | raw duration ms | visual commit ms | stale count | excluded | warnings |")
        lines.append("|---|---|---:|---:|---:|---:|---|")
        for row in stale_rows[:top]:
            warnings_text = ", ".join(str(item) for item in (row.get("measurement_warnings") or []) if str(item))
            label = f"{row.get('input_type', '')}:{row.get('input_name', '')}"
            lines.append(
                f"| `{label}` | `{row.get('input_category', '')}` | {_format_ms(row.get('input_to_settled_ms'))} | "
                f"{_format_ms(row.get('input_to_visual_commit_ms'))} | {row.get('stale_visual_commit_count', 0)} | "
                f"{1 if row.get('excluded_from_latency_ranking') else 0} | `{warnings_text}` |"
            )

    lines.append("### User wait intervals / excluded transactions")
    lines.append("")
    lines.append("Alias: User wait / excluded intervals")
    lines.append("")
    wait_rows = [row for row in summaries if row.get("excluded_from_latency_ranking") or row.get("input_category") == "user_wait"]
    if not wait_rows:
        lines.append("No user-wait or excluded transactions were recorded.")
    else:
        lines.append("| input | category | raw duration ms | excluded wait ms | effective latency ms | reason |")
        lines.append("|---|---|---:|---:|---:|---|")
        for row in wait_rows[:top]:
            label = f"{row.get('input_type', '')}:{row.get('input_name', '')}"
            lines.append(
                f"| `{label}` | `{row.get('input_category', '')}` | {_format_ms(row.get('input_to_settled_ms'))} | "
                f"{_format_ms(row.get('excluded_user_wait_ms'))} | {_format_ms(row.get('effective_latency_ms'))} | `{row.get('exclusion_reason', '')}` |"
            )
    lines.append("")
    lines.append("### Background parser / worker phases")
    lines.append("")
    background_rows = [row for row in responsiveness_type_stats(events) if row["input_category"] == "background"]
    if not background_rows:
        lines.append("No background responsiveness transactions were recorded.")
    else:
        lines.append("| input type | count | effective p95 | settled p95 | blocked |")
        lines.append("|---|---:|---:|---:|---:|")
        for row in background_rows:
            lines.append(f"| `{row['input_type']}` | {row['count']} | {row['effective_latency_p95']:.3f} | {row['settled_p95']:.3f} | {row['blocked_input_event_count']} |")
        phase_counts: dict[str, int] = {}
        for event in events:
            if event.phase != "background_progress":
                continue
            parser = str(event.metadata.get("parser") or "parser")
            phase = str(event.metadata.get("phase") or "progress")
            key = f"{parser}:{phase}"
            phase_counts[key] = phase_counts.get(key, 0) + 1
        if phase_counts:
            lines.append("")
            lines.append("Parser worker progress phases:")
            lines.append("")
            lines.append("| parser phase | events |")
            lines.append("|---|---:|")
            for key, count in sorted(phase_counts.items()):
                lines.append(f"| `{key}` | {count} |")
    lines.append("")
    lines.append("### Least responsive individual inputs")
    lines.append("")
    lines.append("Compatibility alias; v3 excludes stale/user-wait transactions in the next table.")
    lines.append("")
    lines.append("### Least responsive non-excluded individual inputs")
    lines.append("")
    ranked = [row for row in summaries if not row.get("excluded_from_latency_ranking") and row.get("input_category") != "continuous"]
    lines.append("| rank | input | category | operation | first feedback ms | visual commit ms | effective ms | blocked | stale | backlog |")
    lines.append("|---:|---|---|---|---:|---:|---:|---:|---:|---:|")
    def score(row: dict[str, object]) -> float:
        return _float_or_none(row.get("effective_latency_ms")) or _float_or_none(row.get("input_to_visual_commit_ms")) or 0.0
    for idx, row in enumerate(sorted(ranked, key=score, reverse=True)[:top], start=1):
        input_label = f"{row.get('input_type', '')}:{row.get('input_name', '')}"
        lines.append(
            f"| {idx} | `{input_label}` | `{row.get('input_category', '')}` | `{row.get('operation_name', '')}` | {_format_ms(row.get('input_to_first_feedback_ms'))} | "
            f"{_format_ms(row.get('input_to_visual_commit_ms'))} | {_format_ms(row.get('effective_latency_ms'))} | "
            f"{row.get('blocked_input_event_count', 0)} | {row.get('stale_visual_commit_count', 0)} | {row.get('max_backlog_depth', 0)} |"
        )
    lines.append("")
    return "\n".join(lines)

def _category_for(name: str) -> str:
    lowered = name.lower()
    if name == "gui.qt.notify":
        return "qt_event"
    if any(token in lowered for token in ("read_structure", "documents_to_molecules", "open_paths", "add_file_group")):
        return "file_load"
    if any(token in lowered for token in ("display_molecule_from_tree", "set_molecule", "tree_selection", "file_actions.display")):
        return "display_switch"
    if any(token in lowered for token in ("refresh_scene", "build_atoms", "build_bonds", "render", "geometry_only", "dirty_refresh", "refresh_colors", "refresh_style")):
        return "rendering"
    if any(token in lowered for token in ("side_text", "summary_text", "coordinate_text", "calculation_text", "tree_summary")):
        return "side_text"
    if any(token in lowered for token in ("live_edit", "fragment_attach", "builder", "edit_hot")):
        return "builder_edit"
    if any(token in lowered for token in ("cube", "fchk", "gaussian_log", "cif", "volume", "orbital", "mo_display")):
        return "parser_volume"
    return ""


def _fresh_categories() -> dict[str, UxCategory]:
    return {
        key: UxCategory(value.key, value.title, value.version_hint)
        for key, value in _CATEGORIES.items()
    }


def categorize_slow_events(events: Iterable[TraceEvent], *, threshold_ms: float = 50.0) -> dict[str, UxCategory]:
    categories = _fresh_categories()
    for event in events:
        if not event.is_span or event.duration_ms is None or event.duration_ms < threshold_ms:
            continue
        key = _category_for(event.name)
        if not key:
            continue
        categories[key].add(event.name, float(event.duration_ms))
    return {key: value for key, value in categories.items() if value.count > 0}


def _top_stats(stats: dict[str, SpanStats], *, limit: int = 25) -> list[SpanStats]:
    return sorted(stats.values(), key=lambda stat: (stat.exclusive_total_ms, stat.total_ms), reverse=True)[:limit]


def _top_operation_rows(events: Iterable[TraceEvent], *, threshold_ms: float = 50.0, limit: int = 25) -> list[tuple[str, str, int, float, float]]:
    aggregates: dict[tuple[str, str], list[float]] = {}
    for event in events:
        if not event.is_span or event.duration_ms is None or float(event.duration_ms) < threshold_ms:
            continue
        name = str(event.metadata.get("operation_name") or "")
        if not name:
            continue
        root = str(event.metadata.get("operation_root_name") or name)
        aggregates.setdefault((root, name), []).append(float(event.duration_ms))
    rows: list[tuple[str, str, int, float, float]] = []
    for (root, name), values in aggregates.items():
        rows.append((root, name, len(values), sum(values), max(values)))
    return sorted(rows, key=lambda row: (row[3], row[4]), reverse=True)[:limit]




def _tool_view_profile_summary(events: Iterable[TraceEvent]) -> dict[str, object]:
    spans: dict[str, list[float]] = {}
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
        "signal_connect": 0,
        "signal_connect_skipped": 0,
        "controller_dispatch": 0,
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
    }
    combo_rebuilds: dict[str, int] = {}
    for event in events:
        if event.is_span and event.name.startswith("gui.tool_view.") and event.duration_ms is not None:
            spans.setdefault(event.name, []).append(float(event.duration_ms))
        if event.name == "gui.tool_view.update.counters":
            for key in list(counters):
                try:
                    counters[key] += int(float(event.metadata.get(key) or 0))
                except Exception:
                    pass
        elif event.name in {"gui.tool_view.combo_rebuild", "gui.tool_view.combo_cache_hit", "gui.tool_view.combo_cache_miss"}:
            object_name = str(event.metadata.get("object_name") or "<unknown>")
            metric = event.name.rsplit(".", 1)[-1]
            combo_rebuilds[f"{object_name}::{metric}"] = combo_rebuilds.get(f"{object_name}::{metric}", 0) + int(event.metadata.get("amount") or 1)
        elif event.name == "gui.tool_view.update.request_queued":
            counters["update_requested"] += int(event.metadata.get("amount") or 1)
        elif event.name == "gui.tool_view.update.coalesced":
            counters["update_coalesced"] += int(event.metadata.get("amount") or 1)
        elif event.name == "gui.tool_view.update.flush_requested":
            counters["update_flush_requested"] += int(event.metadata.get("amount") or 1)
        elif event.name == "gui.tool_view.update.cancelled":
            counters["update_cancelled"] += int(event.metadata.get("amount") or 1)
    span_rows: list[tuple[str, int, float, float]] = []
    for name, values in spans.items():
        if not values:
            continue
        span_rows.append((name, len(values), sum(values), max(values)))
    span_rows.sort(key=lambda row: (row[2], row[3]), reverse=True)
    combo_rows = sorted(combo_rebuilds.items(), key=lambda row: row[1], reverse=True)
    return {"spans": span_rows, "counters": counters, "combos": combo_rows}

def render_ux_report(events: list[TraceEvent], *, threshold_ms: float = 50.0, top: int = 25) -> str:
    stats, _children, _findings = analyze_events(events)
    categories = categorize_slow_events(events, threshold_ms=threshold_ms)
    lines: list[str] = []
    spans = [event for event in events if event.is_span]
    slow_spans = [event for event in spans if float(event.duration_ms or 0.0) >= threshold_ms]
    lines.append("# Molevia UX latency report")
    lines.append("")
    lines.append(f"- Total events: {len(events)}")
    lines.append(f"- Total spans: {len(spans)}")
    lines.append(f"- Slow threshold: {threshold_ms:.1f} ms")
    lines.append(f"- Slow spans: {len(slow_spans)}")
    lines.append("")
    lines.append("## Slow UX categories")
    lines.append("")
    if not categories:
        lines.append("No categorized slow UX spans were found at this threshold.")
    else:
        lines.append("| rank | category | count | total ms | max ms | representative spans | suggested version |")
        lines.append("|---:|---|---:|---:|---:|---|---|")
        for idx, cat in enumerate(sorted(categories.values(), key=lambda c: c.total_ms, reverse=True), start=1):
            spans_text = ", ".join(f"`{name}`" for name in sorted(cat.spans)[:5])
            lines.append(f"| {idx} | {cat.title} | {cat.count} | {cat.total_ms:.3f} | {cat.max_ms:.3f} | {spans_text} | {cat.version_hint} |")
    lines.append("")
    lines.append("## Slow operation context")
    lines.append("")
    operation_rows = _top_operation_rows(slow_spans, threshold_ms=threshold_ms, limit=top)
    if not operation_rows:
        lines.append("No operation context metadata was found on slow spans.")
    else:
        lines.append("| rank | root operation | current operation | count | total ms | max ms |")
        lines.append("|---:|---|---|---:|---:|---:|")
        for idx, (root, name, count, total_ms, max_ms) in enumerate(operation_rows, start=1):
            lines.append(f"| {idx} | `{root}` | `{name}` | {count} | {total_ms:.3f} | {max_ms:.3f} |")
    lines.append("")
    tool_view = _tool_view_profile_summary(events)
    lines.append("## Tool view profiling")
    lines.append("")
    tool_spans = tool_view.get("spans") or []
    counters = tool_view.get("counters") or {}
    if not tool_spans and not any(int(v) for v in counters.values()):
        lines.append("No tool view profiling events were recorded.")
    else:
        lines.append("### Tool view counters")
        lines.append("")
        lines.append("| metric | count |")
        lines.append("|---|---:|")
        for key in (
            "widget_created",
            "section_created",
            "button_created",
            "combo_rebuild",
            "combo_items",
            "combo_cache_hit",
            "combo_cache_miss",
            "combo_populate_skipped",
            "availability_cache_hit",
            "availability_cache_miss",
            "signal_connect",
            "signal_connect_skipped",
            "state_sync_applied",
            "state_sync_skipped",
            "deferred_detail_scheduled",
            "deferred_detail_applied",
            "deferred_detail_skipped",
            "deferred_detail_cancelled",
            "update_requested",
            "update_coalesced",
            "update_flush_requested",
            "update_cancelled",
            "controller_dispatch",
        ):
            lines.append(f"| `{key}` | {int(counters.get(key, 0))} |")
        lines.append("")
        lines.append("### Tool view spans")
        lines.append("")
        lines.append("| rank | span | count | total ms | max ms |")
        lines.append("|---:|---|---:|---:|---:|")
        for idx, (name, count, total_ms, max_ms) in enumerate(tool_spans[:top], start=1):
            lines.append(f"| {idx} | `{name}` | {count} | {total_ms:.3f} | {max_ms:.3f} |")
        combo_rows = tool_view.get("combos") or []
        if combo_rows:
            lines.append("")
            lines.append("### Combo/list candidate cache activity")
            lines.append("")
            lines.append("| rank | object name / metric | count |")
            lines.append("|---:|---|---:|")
            for idx, (object_name, count) in enumerate(combo_rows[:top], start=1):
                lines.append(f"| {idx} | `{object_name}` | {count} |")
    lines.append("")
    lines.append("## Top spans by estimated exclusive time")
    lines.append("")
    lines.append("| rank | span | count | total ms | exclusive total ms | max ms | p95 ms |")
    lines.append("|---:|---|---:|---:|---:|---:|---:|")
    for idx, stat in enumerate(_top_stats(stats, limit=top), start=1):
        lines.append(
            f"| {idx} | `{stat.name}` | {stat.count} | {stat.total_ms:.3f} | "
            f"{stat.exclusive_total_ms:.3f} | {stat.max_ms:.3f} | {stat.p95_ms:.3f} |"
        )
    lines.append("")
    lines.append("## Slow Qt event handlers")
    lines.append("")
    qt_events = [event for event in slow_spans if event.name == "gui.qt.notify"]
    if not qt_events:
        lines.append("No slow Qt notify events were recorded.")
    else:
        lines.append("| rank | duration ms | event | receiver class | receiver name | operation | parent operation |")
        lines.append("|---:|---:|---|---|---|---|---|")
        for idx, event in enumerate(sorted(qt_events, key=lambda e: float(e.duration_ms or 0.0), reverse=True)[:top], start=1):
            md = event.metadata
            lines.append(
                f"| {idx} | {float(event.duration_ms or 0.0):.3f} | `{md.get('event_name', '')}` | "
                f"`{md.get('receiver_class', '')}` | `{md.get('receiver_name', '')}` | "
                f"`{md.get('operation_name', '')}` | `{md.get('operation_parent_name', '')}` |"
            )
    lines.append("")
    return "\n".join(lines) + "\n"


def render_ux_plan(events: list[TraceEvent], *, threshold_ms: float = 50.0) -> str:
    categories = categorize_slow_events(events, threshold_ms=threshold_ms)
    ordered = sorted(categories.values(), key=lambda c: c.total_ms, reverse=True)
    lines: list[str] = []
    lines.append("# Molevia UX performance improvement plan")
    lines.append("")
    lines.append("This plan is generated from a Molevia UX/performance trace. Review it before implementation and update version numbers if needed.")
    lines.append("")
    if not ordered:
        lines.append("No categorized slow UX spans were found. Collect another trace with a lower threshold or longer interaction sequence.")
        return "\n".join(lines) + "\n"
    lines.append("## Implementation order")
    lines.append("")
    for idx, cat in enumerate(ordered, start=1):
        lines.append(f"### {idx}. {cat.version_hint}: {cat.title}")
        lines.append("")
        lines.append(f"- Trace evidence: {cat.count} slow spans, total {cat.total_ms:.1f} ms, max {cat.max_ms:.1f} ms.")
        lines.append("- Representative spans: " + ", ".join(f"`{name}`" for name in sorted(cat.spans)[:8]))
        if cat.key == "file_load":
            lines.append("- Implementation focus: avoid repeated activation/rendering during load, make expensive summaries lazy, and move more format-specific work behind explicit user actions.")
        elif cat.key == "display_switch":
            lines.append("- Implementation focus: coalesce tree selection changes, preserve camera state without redundant side-panel updates, and avoid rebuilding molecule view for transient selections.")
        elif cat.key == "rendering":
            lines.append("- Implementation focus: expand geometry-only/dirty refresh coverage, cache bond/atom polydata inputs, and reduce forced renders.")
        elif cat.key == "side_text":
            lines.append("- Implementation focus: keep non-visible text tabs dirty, cache generated text per molecule signature, and avoid large string generation during selection changes.")
        elif cat.key == "builder_edit":
            lines.append("- Implementation focus: coalesce live previews, cache moving atom sets, remove duplicate snapshots, and keep topology-invariant edits on geometry-only refresh.")
        elif cat.key == "qt_event":
            lines.append("- Implementation focus: inspect receiver/event pairs in the report, then move expensive handler work to deferred single-shot updates or lazy panels.")
        elif cat.key == "parser_volume":
            lines.append("- Implementation focus: lazy-load heavy arrays, vectorize parsing, and delay VTK image/isosurface construction until the user requests volume display.")
        lines.append("- Required tests: add a regression test for the selected hot path and run the relevant split test group before packaging.")
        lines.append("")
    return "\n".join(lines) + "\n"


def write_category_csv(events: list[TraceEvent], output: Path, *, threshold_ms: float = 50.0) -> None:
    categories = categorize_slow_events(events, threshold_ms=threshold_ms)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["category", "count", "total_ms", "max_ms", "version_hint", "spans"])
        writer.writeheader()
        for cat in sorted(categories.values(), key=lambda c: c.total_ms, reverse=True):
            writer.writerow(
                {
                    "category": cat.title,
                    "count": cat.count,
                    "total_ms": f"{cat.total_ms:.6f}",
                    "max_ms": f"{cat.max_ms:.6f}",
                    "version_hint": cat.version_hint,
                    "spans": ";".join(sorted(cat.spans)),
                }
            )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Analyze Molevia UX latency traces and generate an improvement plan.")
    parser.add_argument("trace", help="Trace ZIP, session directory, or events.jsonl file.")
    parser.add_argument("--threshold-ms", type=float, default=50.0, help="Slow span threshold used for UX categorization.")
    parser.add_argument("--out", default="", help="Markdown UX latency report path. Defaults to stdout.")
    parser.add_argument("--plan-out", default="", help="Optional generated UX improvement plan path.")
    parser.add_argument("--csv-out", default="", help="Optional category CSV path.")
    parser.add_argument("--top", type=int, default=25, help="Number of rows in top tables.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    events = load_trace_events(args.trace)
    report = render_ux_report(events, threshold_ms=max(0.0, float(args.threshold_ms)), top=max(1, int(args.top)))
    responsiveness_events = load_responsiveness_events(args.trace)
    if responsiveness_events:
        report += "\n" + render_responsiveness_report(responsiveness_events, top=max(1, int(args.top)))
    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(report, encoding="utf-8")
        print(str(out))
    else:
        print(report, end="")
    if args.plan_out:
        plan = Path(args.plan_out).expanduser()
        plan.parent.mkdir(parents=True, exist_ok=True)
        plan.write_text(render_ux_plan(events, threshold_ms=max(0.0, float(args.threshold_ms))), encoding="utf-8")
        print(str(plan))
    if args.csv_out:
        write_category_csv(events, Path(args.csv_out).expanduser(), threshold_ms=max(0.0, float(args.threshold_ms)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
