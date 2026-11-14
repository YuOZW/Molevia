from __future__ import annotations

"""Acceptance checker for Molevia UX responsiveness remeasurement logs.

Unlike ``check_ux_trace_quality.py``, this tool evaluates whether a trace meets
UX response targets after the 1.1.141--1.1.148 improvements.  It intentionally
uses input-level responsiveness metrics first, then falls back to selected slow
span metrics for overlay rebuilds.  It can also compare the current trace with a
baseline trace so the next optimization pass can focus only on remaining misses.
"""

import argparse
import json
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.analyze_perf_trace import TraceEvent, analyze_events, load_trace_events
from tools.analyze_ux_trace import (
    ResponsivenessEvent,
    file_open_staging_summaries,
    load_responsiveness_events,
    measurement_quality_details,
    responsiveness_input_summaries,
    responsiveness_type_stats,
    trace_quality_score,
    tree_burst_summaries,
)


@dataclass(frozen=True)
class TargetProfile:
    name: str
    description: str
    trace_quality_score_min: float = 70.0
    tree_navigation_blocked_max: float = 0.0
    tree_navigation_lazy_resolve_max: float = 0.0
    tree_navigation_effective_p95_ms: float = 80.0
    tree_final_commit_effective_p95_ms: float = 120.0
    file_open_first_structure_visible_p95_ms: float = 150.0
    viewport_drag_frame_visual_p95_ms: float = 16.0
    viewport_drag_max_frame_gap_ms: float = 80.0
    viewport_drag_missed_frame_50ms_max: float = 3.0
    crystal_overlay_effective_p95_ms: float = 100.0
    crystal_overlay_span_max_ms: float = 100.0
    user_wait_not_excluded_max: float = 0.0
    stale_visual_commit_unexcluded_max: float = 0.0


TARGET_PROFILES: dict[str, TargetProfile] = {
    "balanced": TargetProfile(
        name="balanced",
        description="Default 1.1.149 acceptance profile for post-1.1.148 remeasurement.",
    ),
    "strict": TargetProfile(
        name="strict",
        description="Stricter profile for release-candidate UX regression gates.",
        trace_quality_score_min=85.0,
        tree_navigation_effective_p95_ms=60.0,
        tree_final_commit_effective_p95_ms=100.0,
        viewport_drag_frame_visual_p95_ms=14.0,
        viewport_drag_max_frame_gap_ms=50.0,
        viewport_drag_missed_frame_50ms_max=0.0,
        crystal_overlay_effective_p95_ms=80.0,
        crystal_overlay_span_max_ms=80.0,
    ),
    "loose": TargetProfile(
        name="loose",
        description="Loose profile for exploratory traces on slow or virtualized machines.",
        trace_quality_score_min=60.0,
        tree_navigation_effective_p95_ms=120.0,
        tree_final_commit_effective_p95_ms=180.0,
        file_open_first_structure_visible_p95_ms=250.0,
        viewport_drag_frame_visual_p95_ms=24.0,
        viewport_drag_max_frame_gap_ms=150.0,
        viewport_drag_missed_frame_50ms_max=10.0,
        crystal_overlay_effective_p95_ms=160.0,
        crystal_overlay_span_max_ms=160.0,
    ),
}


@dataclass(frozen=True)
class AcceptanceCheck:
    key: str
    title: str
    value: float | None
    target: float
    comparator: str
    status: str
    severity: str
    detail: str = ""


@dataclass(frozen=True)
class AcceptanceResult:
    profile: TargetProfile
    metrics: dict[str, float | None]
    checks: list[AcceptanceCheck]
    responsiveness_events: int
    performance_events: int

    @property
    def failed(self) -> bool:
        return any(check.status == "FAIL" for check in self.checks)

    @property
    def review(self) -> bool:
        return any(check.status == "REVIEW" for check in self.checks)

    @property
    def passed(self) -> bool:
        return not self.failed and not self.review


def _p95(values: Iterable[float | None]) -> float | None:
    nums = sorted(float(v) for v in values if v is not None)
    if not nums:
        return None
    if len(nums) == 1:
        return nums[0]
    idx = max(0, min(len(nums) - 1, int(round(0.95 * (len(nums) - 1)))))
    return nums[idx]


def _sum(values: Iterable[float | int | None]) -> float:
    return sum(float(v) for v in values if v is not None)


def _max(values: Iterable[float | None]) -> float | None:
    nums = [float(v) for v in values if v is not None]
    return max(nums) if nums else None


def _load_perf_events_optional(source: str | Path) -> list[TraceEvent]:
    try:
        return load_trace_events(source)
    except (FileNotFoundError, KeyError, json.JSONDecodeError, zipfile.BadZipFile):
        return []


def _rows_for_input_type(rows: list[dict[str, Any]], *input_types: str) -> list[dict[str, Any]]:
    wanted = set(input_types)
    return [row for row in rows if str(row.get("input_type") or "") in wanted]


def _effective_p95(rows: list[dict[str, Any]]) -> float | None:
    return _p95(float(row["effective_latency_ms"]) for row in rows if row.get("effective_latency_ms") is not None and not row.get("excluded_from_latency_ranking"))


def _tree_navigation_latency_p95(rows: list[dict[str, Any]]) -> float | None:
    # tree_navigation is a continuous key-repeat burst.  Do not use settled or
    # effective_latency_ms here because those can include the user's key-hold
    # duration.  The acceptance target is for highlight/preview responsiveness.
    values: list[float] = []
    for row in rows:
        if row.get("excluded_from_latency_ranking"):
            continue
        value = row.get("input_to_visual_commit_ms")
        if value is None:
            value = row.get("input_to_first_feedback_ms")
        parsed = _float_metric(value)
        if parsed is not None:
            values.append(parsed)
    return _p95(values)


def _extract_metrics(responsiveness_events: list[ResponsivenessEvent], perf_events: list[TraceEvent]) -> dict[str, float | None]:
    summaries = responsiveness_input_summaries(responsiveness_events)
    details = measurement_quality_details(responsiveness_events)
    type_stats = responsiveness_type_stats(responsiveness_events)
    by_type = {str(row.get("input_type") or ""): row for row in type_stats}

    tree_rows = _rows_for_input_type(summaries, "tree_navigation", "tree_key_repeat_burst")
    tree_commit_rows = _rows_for_input_type(summaries, "tree_navigation_final_commit")
    tree_bursts = tree_burst_summaries(responsiveness_events)
    file_rows = file_open_staging_summaries(responsiveness_events)

    viewport_drag = by_type.get("viewport_drag", {})
    overlay_rows = [
        row
        for row in summaries
        if "overlay" in str(row.get("input_type") or "").lower()
        or "overlay" in str(row.get("input_name") or "").lower()
        or "overlay" in str(row.get("operation_name") or "").lower()
    ]

    perf_stats = {}
    if perf_events:
        perf_stats, _children, _findings = analyze_events(perf_events)
    overlay_span_max = _max(
        stat.max_ms
        for name, stat in perf_stats.items()
        if any(token in name for token in ("crystal_overlay", "build_crystal_overlay_category", "refresh_crystal_overlay"))
    )

    stale_summary_rows = [row for row in summaries if int(row.get("stale_visual_commit_count") or 0) > 0]
    stale_unexcluded = sum(1 for row in stale_summary_rows if not row.get("excluded_from_latency_ranking"))

    metrics: dict[str, float | None] = {
        "trace_quality_score": float(trace_quality_score(responsiveness_events)),
        "transaction_count": float(len(summaries)),
        "event_count": float(len(responsiveness_events)),
        "tree_navigation_effective_p95_ms": _tree_navigation_latency_p95(tree_rows),
        "tree_navigation_blocked_count": _sum(row.get("blocked_input_event_count") for row in tree_rows),
        "tree_navigation_lazy_resolve_count": _sum(row.get("lazy_resolve_count") for row in tree_rows),
        "tree_final_commit_effective_p95_ms": _effective_p95(tree_commit_rows),
        "tree_final_commit_latency_p95_ms": _p95(float(row.get("final_commit_latency_ms") or 0.0) for row in tree_commit_rows if row.get("final_commit_latency_ms") is not None),
        "tree_burst_count": float(len(tree_bursts)),
        "file_open_first_structure_visible_p95_ms": _p95(float(row["first_structure_visible_ms"]) for row in file_rows if row.get("first_structure_visible_ms") not in (None, "")),
        "file_open_staging_rows": float(len(file_rows)),
        "viewport_drag_frame_visual_p95_ms": _float_metric(viewport_drag.get("frame_visual_commit_p95")),
        "viewport_drag_max_frame_gap_ms": _float_metric(viewport_drag.get("max_frame_gap_ms")),
        "viewport_drag_missed_frame_50ms": _sum(row.get("missed_frame_count_50ms") for row in summaries if str(row.get("input_type") or "") == "viewport_drag"),
        "crystal_overlay_effective_p95_ms": _effective_p95(overlay_rows),
        "crystal_overlay_span_max_ms": overlay_span_max,
        "user_wait_not_excluded_count": _float_metric(details.get("user_wait_not_excluded_count")),
        "stale_visual_commit_unexcluded_count": float(stale_unexcluded),
        "missing_visual_commit_done_count": _float_metric(details.get("missing_visual_commit_done_count")),
        "continuous_without_frame_pacing_count": _float_metric(details.get("continuous_without_frame_pacing_count")),
    }
    return metrics


def _float_metric(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _check_max(key: str, title: str, value: float | None, target: float, *, severity: str = "fail", detail: str = "") -> AcceptanceCheck:
    if value is None:
        return AcceptanceCheck(key, title, None, target, "<=", "REVIEW", severity, detail or "metric was not present in this trace")
    return AcceptanceCheck(key, title, value, target, "<=", "PASS" if value <= target else "FAIL", severity, detail)


def _check_min(key: str, title: str, value: float | None, target: float, *, severity: str = "fail", detail: str = "") -> AcceptanceCheck:
    if value is None:
        return AcceptanceCheck(key, title, None, target, ">=", "REVIEW", severity, detail or "metric was not present in this trace")
    return AcceptanceCheck(key, title, value, target, ">=", "PASS" if value >= target else "FAIL", severity, detail)


def evaluate_trace(source: str | Path, *, profile: TargetProfile | str = "balanced") -> AcceptanceResult:
    profile_obj = TARGET_PROFILES[profile] if isinstance(profile, str) else profile
    responsiveness_events = load_responsiveness_events(source)
    perf_events = _load_perf_events_optional(source)
    metrics = _extract_metrics(responsiveness_events, perf_events)
    checks = [
        _check_min("trace_quality_score", "Trace quality score", metrics.get("trace_quality_score"), profile_obj.trace_quality_score_min, detail="Fix measurement gaps before comparing UX latency."),
        _check_max("tree_navigation_blocked_count", "Tree navigation blocked events", metrics.get("tree_navigation_blocked_count"), profile_obj.tree_navigation_blocked_max, detail="Key-repeat navigation should not run blocking lazy work."),
        _check_max("tree_navigation_lazy_resolve_count", "Tree navigation lazy resolve count", metrics.get("tree_navigation_lazy_resolve_count"), profile_obj.tree_navigation_lazy_resolve_max, detail="Lazy Gaussian/CIF resolution should be limited to final commit or explicit detail actions."),
        _check_max("tree_navigation_effective_p95_ms", "Tree navigation effective p95", metrics.get("tree_navigation_effective_p95_ms"), profile_obj.tree_navigation_effective_p95_ms),
        _check_max("tree_final_commit_effective_p95_ms", "Tree final commit effective p95", metrics.get("tree_final_commit_effective_p95_ms"), profile_obj.tree_final_commit_effective_p95_ms),
        _check_max("file_open_first_structure_visible_p95_ms", "File open first structure visible p95", metrics.get("file_open_first_structure_visible_p95_ms"), profile_obj.file_open_first_structure_visible_p95_ms),
        _check_max("viewport_drag_frame_visual_p95_ms", "Viewport drag frame visual p95", metrics.get("viewport_drag_frame_visual_p95_ms"), profile_obj.viewport_drag_frame_visual_p95_ms),
        _check_max("viewport_drag_max_frame_gap_ms", "Viewport drag max frame gap", metrics.get("viewport_drag_max_frame_gap_ms"), profile_obj.viewport_drag_max_frame_gap_ms),
        _check_max("viewport_drag_missed_frame_50ms", "Viewport drag missed frames >50 ms", metrics.get("viewport_drag_missed_frame_50ms"), profile_obj.viewport_drag_missed_frame_50ms_max),
        _check_max("crystal_overlay_effective_p95_ms", "Crystal overlay effective p95", metrics.get("crystal_overlay_effective_p95_ms"), profile_obj.crystal_overlay_effective_p95_ms, severity="review", detail="Review if no overlay toggle was exercised in the measurement protocol."),
        _check_max("crystal_overlay_span_max_ms", "Crystal overlay span max", metrics.get("crystal_overlay_span_max_ms"), profile_obj.crystal_overlay_span_max_ms, severity="review", detail="Uses performance events; review if events.jsonl was not present."),
        _check_max("user_wait_not_excluded_count", "User wait not excluded", metrics.get("user_wait_not_excluded_count"), profile_obj.user_wait_not_excluded_max),
        _check_max("stale_visual_commit_unexcluded_count", "Unexcluded stale visual commits", metrics.get("stale_visual_commit_unexcluded_count"), profile_obj.stale_visual_commit_unexcluded_max),
    ]
    return AcceptanceResult(
        profile=profile_obj,
        metrics=metrics,
        checks=checks,
        responsiveness_events=len(responsiveness_events),
        performance_events=len(perf_events),
    )


def _format_value(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def render_acceptance_report(result: AcceptanceResult, *, baseline: AcceptanceResult | None = None) -> str:
    lines: list[str] = []
    verdict = "FAIL" if result.failed else "REVIEW" if result.review else "PASS"
    lines.append("# Molevia UX responsiveness acceptance report")
    lines.append("")
    lines.append(f"- Profile: `{result.profile.name}` — {result.profile.description}")
    lines.append(f"- Verdict: **{verdict}**")
    lines.append(f"- Responsiveness events: {result.responsiveness_events}")
    lines.append(f"- Performance events: {result.performance_events}")
    lines.append("")
    lines.append("## Acceptance checks")
    lines.append("")
    lines.append("| status | check | value | target | comparator | detail |")
    lines.append("|---|---|---:|---:|---|---|")
    for check in result.checks:
        detail = check.detail.replace("|", "\\|")
        lines.append(f"| {check.status} | {check.title} | {_format_value(check.value)} | {check.target:.3f} | `{check.comparator}` | {detail} |")
    lines.append("")
    if baseline is not None:
        lines.append("## Baseline comparison")
        lines.append("")
        lines.append("| metric | baseline | current | delta | direction |")
        lines.append("|---|---:|---:|---:|---|")
        keys = sorted(set(baseline.metrics) | set(result.metrics))
        for key in keys:
            before = baseline.metrics.get(key)
            after = result.metrics.get(key)
            if before is None or after is None:
                delta = None
                direction = "n/a"
            else:
                delta = float(after) - float(before)
                direction = "improved" if delta < 0 else "worse" if delta > 0 else "unchanged"
            lines.append(f"| `{key}` | {_format_value(before)} | {_format_value(after)} | {_format_value(delta)} | {direction} |")
        lines.append("")
    lines.append("## Remaining improvement targets")
    lines.append("")
    failed = [check for check in result.checks if check.status != "PASS"]
    if not failed:
        lines.append("All configured acceptance targets passed. Re-run the same protocol after future UX changes to detect regressions.")
    else:
        for check in failed:
            lines.append(f"- {check.status}: {check.title} is {_format_value(check.value)}; target is {check.comparator} {check.target:.3f}.")
    lines.append("")
    return "\n".join(lines)


def write_json_result(result: AcceptanceResult, path: Path, *, baseline: AcceptanceResult | None = None) -> None:
    payload = {
        "profile": result.profile.name,
        "passed": result.passed,
        "failed": result.failed,
        "review": result.review,
        "metrics": result.metrics,
        "checks": [check.__dict__ for check in result.checks],
    }
    if baseline is not None:
        payload["baseline_metrics"] = baseline.metrics
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check Molevia UX responsiveness acceptance targets.")
    parser.add_argument("trace", help="Current trace ZIP/session directory/responsiveness_events.jsonl.")
    parser.add_argument("--profile", choices=sorted(TARGET_PROFILES), default="balanced", help="Acceptance target profile.")
    parser.add_argument("--baseline", default="", help="Optional baseline trace for before/after comparison.")
    parser.add_argument("--out", default="", help="Optional Markdown output path. Defaults to stdout.")
    parser.add_argument("--json-out", default="", help="Optional JSON output path.")
    parser.add_argument("--strict", action="store_true", help="Return non-zero when any acceptance check fails. REVIEW-only traces return 0.")
    parser.add_argument("--strict-review", action="store_true", help="Return non-zero for FAIL or REVIEW checks.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    result = evaluate_trace(args.trace, profile=args.profile)
    baseline = evaluate_trace(args.baseline, profile=args.profile) if args.baseline else None
    report = render_acceptance_report(result, baseline=baseline)
    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(report, encoding="utf-8")
        print(str(out))
    else:
        print(report)
    if args.json_out:
        write_json_result(result, Path(args.json_out).expanduser(), baseline=baseline)
        print(str(Path(args.json_out).expanduser()))
    if args.strict_review and not result.passed:
        return 1
    if args.strict and result.failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
