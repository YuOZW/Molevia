from __future__ import annotations

"""Validate Molevia responsiveness trace quality before UX conclusions.

The checker is deliberately about measurement quality, not about performance
acceptance.  It verifies that a remeasurement run has the files, schema, input
category coverage, visual-commit completeness, user-wait exclusion, and
continuous-input frame pacing needed before the trace is used as evidence for
UX bottlenecks.
"""

import argparse
import csv
import json
import tempfile
import zipfile
from pathlib import Path
from typing import Iterable

from tools.analyze_ux_trace import (
    load_responsiveness_events,
    measurement_quality_details,
    measurement_quality_warnings,
    responsiveness_input_summaries,
    trace_quality_score,
)

REQUIRED_TRACE_FILES = ("responsiveness_events.jsonl", "responsiveness_summary.csv")
REQUIRED_EVENT_FIELDS = {
    "schema_version",
    "index",
    "phase",
    "input_id",
    "input_type",
    "input_category",
    "input_name",
    "elapsed_ms",
    "metadata",
}
REQUIRED_SUMMARY_FIELDS = {
    "input_id",
    "input_type",
    "input_category",
    "input_name",
    "input_to_first_feedback_ms",
    "input_to_visual_commit_ms",
    "input_to_settled_ms",
    "effective_latency_ms",
    "excluded_from_latency_ranking",
    "exclusion_reason",
    "excluded_user_wait_ms",
    "gesture_duration_ms",
    "frame_visual_commit_p95_ms",
    "max_frame_gap_ms",
    "blocked_input_event_count",
    "coalesced_input_count",
    "dropped_input_count",
    "metadata_json",
}


def _candidate_texts(source: str | Path, filename: str) -> list[str]:
    path = Path(source).expanduser()
    if path.is_file() and path.suffix.lower() == ".zip":
        texts: list[str] = []
        with zipfile.ZipFile(path) as zf:
            for name in sorted(zf.namelist()):
                if name.endswith("/" + filename) or name == filename:
                    texts.append(zf.read(name).decode("utf-8"))
        return texts
    if path.is_file() and path.name == filename:
        return [path.read_text(encoding="utf-8")]
    if path.is_dir():
        direct = path / filename
        candidates = [direct] if direct.is_file() else []
        candidates.extend(sorted(p for p in path.rglob(filename) if p != direct))
        return [candidate.read_text(encoding="utf-8") for candidate in candidates]
    return []


def trace_file_presence(source: str | Path) -> dict[str, bool]:
    return {filename: bool(_candidate_texts(source, filename)) for filename in REQUIRED_TRACE_FILES}


def load_summary_rows(source: str | Path) -> list[dict[str, str]]:
    texts = _candidate_texts(source, "responsiveness_summary.csv")
    if not texts:
        return []
    return list(csv.DictReader(texts[0].splitlines()))


def load_event_payloads(source: str | Path) -> list[dict[str, object]]:
    texts = _candidate_texts(source, "responsiveness_events.jsonl")
    if not texts:
        return []
    rows: list[dict[str, object]] = []
    for line in texts[0].splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            rows.append({"_decode_error": line})
    return rows


def schema_gaps(source: str | Path) -> dict[str, list[str]]:
    events = load_event_payloads(source)
    summaries = load_summary_rows(source)
    event_fields = set(events[0].keys()) if events else set()
    summary_fields = set(summaries[0].keys()) if summaries else set()
    return {
        "event_missing_fields": sorted(REQUIRED_EVENT_FIELDS - event_fields) if events else sorted(REQUIRED_EVENT_FIELDS),
        "summary_missing_fields": sorted(REQUIRED_SUMMARY_FIELDS - summary_fields) if summaries else sorted(REQUIRED_SUMMARY_FIELDS),
    }


def _category_counts(rows: Iterable[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        category = str(row.get("input_category") or "legacy")
        counts[category] = counts.get(category, 0) + 1
    return counts


def render_quality_report(source: str | Path) -> str:
    events = load_responsiveness_events(source)
    summaries = responsiveness_input_summaries(events)
    summary_rows = load_summary_rows(source)
    warnings = measurement_quality_warnings(events)
    details = measurement_quality_details(events)
    presence = trace_file_presence(source)
    gaps = schema_gaps(source)
    categories = _category_counts(summaries)

    missing_visual = int(details.get("missing_visual_commit_done_count") or 0)
    excluded = int(details.get("excluded_transaction_count") or 0)
    continuous = int(details.get("continuous_transaction_count") or 0)
    user_wait = int(details.get("user_wait_transaction_count") or 0)
    continuous_without_frame = int(details.get("continuous_without_frame_pacing_count") or 0)
    user_wait_not_excluded = int(details.get("user_wait_not_excluded_count") or 0)
    stale_visual = int(details.get("stale_visual_commit_event_count") or 0)

    lines: list[str] = []
    lines.append("# Molevia UX trace quality check")
    lines.append("")
    lines.append(f"- Responsiveness events: {len(events)}")
    lines.append(f"- Input transactions from events: {len(summaries)}")
    lines.append(f"- Summary CSV rows: {len(summary_rows)}")
    lines.append(f"- Trace quality score: {trace_quality_score(events)}/100")
    lines.append(f"- Missing visual_commit_done candidates: {missing_visual}")
    lines.append(f"- Excluded/user-wait transactions: {excluded}")
    lines.append(f"- Continuous transactions: {continuous}")
    lines.append("")

    lines.append("## Required trace files")
    lines.append("")
    lines.append("| file | status |")
    lines.append("|---|---|")
    for filename in REQUIRED_TRACE_FILES:
        lines.append(f"| `{filename}` | {'present' if presence.get(filename) else 'missing'} |")
    lines.append("")

    lines.append("## Schema check")
    lines.append("")
    event_missing = gaps["event_missing_fields"]
    summary_missing = gaps["summary_missing_fields"]
    lines.append(f"- Event schema missing fields: {', '.join(event_missing) if event_missing else 'none'}")
    lines.append(f"- Summary schema missing fields: {', '.join(summary_missing) if summary_missing else 'none'}")
    lines.append("")

    lines.append("## Input category coverage")
    lines.append("")
    if categories:
        lines.append("| input_category | transactions |")
        lines.append("|---|---:|")
        for category, count in sorted(categories.items()):
            lines.append(f"| `{category}` | {count} |")
    else:
        lines.append("No input categories were found.")
    lines.append("")

    lines.append("## Visual commit completeness")
    lines.append("")
    lines.append(f"- Missing visual_commit_done candidates: {missing_visual}")
    lines.append(f"- Missing first_feedback candidates: {int(details.get('missing_first_feedback_count') or 0)}")
    lines.append(f"- Orphan visual_commit_done events: {int(details.get('orphan_visual_commit_done_count') or 0)}")
    lines.append(f"- Stale visual commits isolated: {stale_visual}")
    lines.append("")

    lines.append("## Stale attribution guard")
    lines.append("")
    lines.append(f"- Stale visual commits isolated from latency ranking: {stale_visual}")
    if stale_visual:
        lines.append("- PASS: delayed visual commits were classified as stale measurement attribution instead of UX latency.")
    else:
        lines.append("- INFO: no stale visual commits were observed in this trace.")
    lines.append("")

    lines.append("## User wait exclusion")
    lines.append("")
    lines.append(f"- User-wait transactions: {user_wait}")
    lines.append(f"- User-wait transactions not excluded: {user_wait_not_excluded}")
    lines.append(f"- Total excluded user wait ms: {float(details.get('excluded_user_wait_ms') or 0.0):.3f}")
    lines.append("")

    lines.append("## Continuous gesture ranking guard")
    lines.append("")
    lines.append(f"- Continuous transactions: {continuous}")
    lines.append(f"- Continuous transactions without frame pacing data: {continuous_without_frame}")
    if continuous and not continuous_without_frame:
        lines.append("- PASS: continuous gestures can be evaluated by frame pacing instead of settled duration.")
    elif continuous:
        lines.append("- REVIEW: some continuous gestures lack frame pacing; do not treat settled duration as UX lag.")
    else:
        lines.append("- INFO: no continuous gestures were present in this trace.")
    lines.append("")

    lines.append("## Warnings")
    lines.append("")
    if warnings:
        for warning in warnings:
            lines.append(f"- WARNING: {warning}")
    else:
        lines.append("- No major trace quality warnings detected.")
    lines.append("")

    lines.append("## Verdict")
    lines.append("")
    score = trace_quality_score(events)
    if not events:
        lines.append("FAIL: responsiveness_events.jsonl was not found or was empty.")
    elif not presence.get("responsiveness_summary.csv"):
        lines.append("REVIEW: responsiveness_summary.csv is missing. Re-run with a build that writes summary rows before comparing UX latency.")
    elif score < 70:
        lines.append("REVIEW: trace quality is low. Fix measurement gaps before treating latency rankings as UX bottlenecks.")
    else:
        lines.append("PASS: trace quality is sufficient for measurement-only reanalysis.")
    lines.append("")
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check Molevia responsiveness trace quality.")
    parser.add_argument("trace", help="Trace ZIP, session directory, or responsiveness_events.jsonl file.")
    parser.add_argument("--out", default="", help="Optional Markdown output path. Defaults to stdout.")
    parser.add_argument("--strict", action="store_true", help="Return non-zero when the trace quality verdict is not PASS.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    report = render_quality_report(args.trace)
    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(report, encoding="utf-8")
        print(str(out))
    else:
        print(report)
    if args.strict and "PASS: trace quality is sufficient" not in report:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
