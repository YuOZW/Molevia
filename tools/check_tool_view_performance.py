from __future__ import annotations

"""Acceptance checker for Molevia tool-view generation traces.

This checker is intentionally separate from the broader UX responsiveness gate.
It focuses on the counters and spans added in 1.1.151--1.1.159 so a trace can
answer one question quickly: is the tool view being rebuilt too often or too
expensively?
"""

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.analyze_perf_trace import TraceEvent, load_trace_events


@dataclass(frozen=True)
class ToolViewTargets:
    profile: str
    build_total_p95_ms: float
    widgets_per_update_max: float
    rebuild_updates_max_ratio: float
    combo_rebuild_per_update_max: float
    signal_connect_per_update_max: float


TARGETS: dict[str, ToolViewTargets] = {
    "balanced": ToolViewTargets(
        profile="balanced",
        build_total_p95_ms=120.0,
        widgets_per_update_max=80.0,
        rebuild_updates_max_ratio=0.35,
        combo_rebuild_per_update_max=8.0,
        signal_connect_per_update_max=80.0,
    ),
    "strict": ToolViewTargets(
        profile="strict",
        build_total_p95_ms=80.0,
        widgets_per_update_max=40.0,
        rebuild_updates_max_ratio=0.20,
        combo_rebuild_per_update_max=4.0,
        signal_connect_per_update_max=40.0,
    ),
    "loose": ToolViewTargets(
        profile="loose",
        build_total_p95_ms=180.0,
        widgets_per_update_max=140.0,
        rebuild_updates_max_ratio=0.50,
        combo_rebuild_per_update_max=12.0,
        signal_connect_per_update_max=140.0,
    ),
}


@dataclass(frozen=True)
class ToolViewCheck:
    key: str
    title: str
    value: float | None
    target: float
    status: str
    detail: str = ""


@dataclass(frozen=True)
class ToolViewAcceptanceResult:
    profile: ToolViewTargets
    metrics: dict[str, float | None]
    checks: list[ToolViewCheck]

    @property
    def failed(self) -> bool:
        return any(check.status == "FAIL" for check in self.checks)


def _p95(values: Iterable[float]) -> float | None:
    nums = sorted(float(v) for v in values)
    if not nums:
        return None
    if len(nums) == 1:
        return nums[0]
    idx = max(0, min(len(nums) - 1, int(round(0.95 * (len(nums) - 1)))))
    return nums[idx]


def _safe_float(value: Any) -> float:
    try:
        return float(value or 0.0)
    except Exception:
        return 0.0


def extract_tool_view_metrics(events: list[TraceEvent]) -> dict[str, float | None]:
    counter_rows = [event.metadata for event in events if event.name == "gui.tool_view.update.counters"]
    update_count = float(len(counter_rows))
    build_spans = [float(event.duration_ms or 0.0) for event in events if event.name == "gui.tool_view.build.total" and event.duration_ms is not None]
    sync_spans = [float(event.duration_ms or 0.0) for event in events if event.name == "gui.tool_view.sync.total" and event.duration_ms is not None]
    persistent_hits = sum(1 for event in events if event.name == "gui.tool_view.persistent_page.hit")
    controller_dispatches = sum(1 for event in events if event.name == "gui.tool_view.controller.dispatch")

    totals: dict[str, float] = {}
    for row in counter_rows:
        for key, value in row.items():
            if key in {"workflow_state", "tree_kind", "signature_hit", "build_signature_hit", "sync_signature_hit", "persistent_page_hit"}:
                continue
            totals[key] = totals.get(key, 0.0) + _safe_float(value)

    rebuild_updates = sum(1 for row in counter_rows if not bool(row.get("build_signature_hit")) and not bool(row.get("persistent_page_hit")))
    widgets_per_update = (totals.get("widget_created", 0.0) / update_count) if update_count else None
    combo_rebuild_per_update = (totals.get("combo_rebuild", 0.0) / update_count) if update_count else None
    signal_connect_per_update = (totals.get("signal_connect", 0.0) / update_count) if update_count else None
    rebuild_ratio = (float(rebuild_updates) / update_count) if update_count else None

    return {
        "update_count": update_count,
        "build_total_p95_ms": _p95(build_spans),
        "sync_total_p95_ms": _p95(sync_spans),
        "widgets_per_update": widgets_per_update,
        "rebuild_updates_ratio": rebuild_ratio,
        "combo_rebuild_per_update": combo_rebuild_per_update,
        "signal_connect_per_update": signal_connect_per_update,
        "persistent_page_hit_count": float(persistent_hits),
        "controller_dispatch_count": float(controller_dispatches),
        **{f"counter_{key}": value for key, value in sorted(totals.items())},
    }


def evaluate_tool_view_trace(source: str | Path, *, profile: str = "balanced") -> ToolViewAcceptanceResult:
    events = load_trace_events(source)
    targets = TARGETS[profile]
    metrics = extract_tool_view_metrics(events)

    def max_check(key: str, title: str, target: float, detail: str = "") -> ToolViewCheck:
        value = metrics.get(key)
        status = "MISSING" if value is None else ("PASS" if float(value) <= target else "FAIL")
        return ToolViewCheck(key=key, title=title, value=value, target=target, status=status, detail=detail)

    checks = [
        max_check("build_total_p95_ms", "Tool-view full build p95", targets.build_total_p95_ms),
        max_check("widgets_per_update", "Widgets created per update", targets.widgets_per_update_max),
        max_check("rebuild_updates_ratio", "Full rebuild update ratio", targets.rebuild_updates_max_ratio),
        max_check("combo_rebuild_per_update", "Combo rebuilds per update", targets.combo_rebuild_per_update_max),
        max_check("signal_connect_per_update", "Signal connects per update", targets.signal_connect_per_update_max),
    ]
    return ToolViewAcceptanceResult(profile=targets, metrics=metrics, checks=checks)


def render_tool_view_acceptance_markdown(result: ToolViewAcceptanceResult) -> str:
    lines = [
        "# Molevia tool-view performance acceptance",
        "",
        f"- Profile: `{result.profile.profile}`",
        f"- Overall status: `{'FAIL' if result.failed else 'PASS'}`",
        "",
        "## Checks",
        "",
        "| status | metric | value | target | detail |",
        "|---|---|---:|---:|---|",
    ]
    for check in result.checks:
        value = "-" if check.value is None else f"{check.value:.3f}"
        lines.append(f"| {check.status} | {check.title} | {value} | {check.target:.3f} | {check.detail} |")
    lines.extend(["", "## Metrics", "", "| metric | value |", "|---|---:|"])
    for key, value in sorted(result.metrics.items()):
        lines.append(f"| `{key}` | {'-' if value is None else f'{value:.3f}'} |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", help="Trace directory, events.jsonl, or session ZIP")
    parser.add_argument("--profile", choices=sorted(TARGETS), default="balanced")
    parser.add_argument("--out", help="Optional Markdown report path")
    parser.add_argument("--json-out", help="Optional JSON metrics path")
    parser.add_argument("--strict", action="store_true", help="Return non-zero if any check fails")
    args = parser.parse_args(argv)

    result = evaluate_tool_view_trace(args.trace, profile=args.profile)
    report = render_tool_view_acceptance_markdown(result)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
    else:
        print(report)
    if args.json_out:
        payload = {
            "profile": result.profile.profile,
            "failed": result.failed,
            "metrics": result.metrics,
            "checks": [check.__dict__ for check in result.checks],
        }
        Path(args.json_out).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return 1 if args.strict and result.failed else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
