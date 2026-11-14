from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import statistics
import sys
import tempfile
import zipfile
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class TraceEvent:
    index: int
    timestamp: datetime
    kind: str
    name: str
    duration_ms: float | None
    thread_id: str
    metadata: dict[str, Any]

    @property
    def is_span(self) -> bool:
        return self.kind == "span" and self.duration_ms is not None

    @property
    def start(self) -> datetime:
        if self.duration_ms is None:
            return self.timestamp
        return self.timestamp - timedelta(milliseconds=float(self.duration_ms))

    @property
    def end(self) -> datetime:
        return self.timestamp


@dataclass
class SpanStats:
    name: str
    count: int = 0
    total_ms: float = 0.0
    min_ms: float = float("inf")
    max_ms: float = 0.0
    exclusive_total_ms: float = 0.0
    exclusive_max_ms: float = 0.0
    samples: list[float] = field(default_factory=list)

    def add(self, duration_ms: float, exclusive_ms: float | None = None) -> None:
        self.count += 1
        self.total_ms += duration_ms
        self.min_ms = min(self.min_ms, duration_ms)
        self.max_ms = max(self.max_ms, duration_ms)
        self.samples.append(duration_ms)
        if exclusive_ms is not None:
            self.exclusive_total_ms += exclusive_ms
            self.exclusive_max_ms = max(self.exclusive_max_ms, exclusive_ms)

    @property
    def mean_ms(self) -> float:
        return self.total_ms / self.count if self.count else 0.0

    @property
    def min_value_ms(self) -> float:
        return 0.0 if self.min_ms == float("inf") else self.min_ms

    @property
    def p95_ms(self) -> float:
        if not self.samples:
            return 0.0
        if len(self.samples) == 1:
            return self.samples[0]
        values = sorted(self.samples)
        idx = max(0, min(len(values) - 1, int(round(0.95 * (len(values) - 1)))))
        return values[idx]


@dataclass(frozen=True)
class DuplicateDisplayFinding:
    parent_index: int
    path: str
    display_count: int
    total_display_ms: float
    durations_ms: tuple[float, ...]


def _parse_time(value: str) -> datetime:
    text = str(value or "").strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _load_jsonl(path: Path) -> list[TraceEvent]:
    events: list[TraceEvent] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        duration = payload.get("duration_ms")
        events.append(
            TraceEvent(
                index=int(payload.get("index", len(events) + 1)),
                timestamp=_parse_time(str(payload.get("timestamp_iso") or "")),
                kind=str(payload.get("kind") or ""),
                name=str(payload.get("name") or ""),
                duration_ms=None if duration in (None, "") else float(duration),
                thread_id=str(payload.get("thread_id") or ""),
                metadata=dict(payload.get("metadata") or {}),
            )
        )
    return events


def _find_events_jsonl(root: Path) -> Path:
    if root.is_file() and root.name == "events.jsonl":
        return root
    if root.is_dir():
        direct = root / "events.jsonl"
        if direct.is_file():
            return direct
        matches = sorted(root.rglob("events.jsonl"))
        if matches:
            return matches[0]
    raise FileNotFoundError(f"events.jsonl not found under: {root}")


def load_trace_events(source: str | Path) -> list[TraceEvent]:
    path = Path(source).expanduser()
    if path.is_file() and path.suffix.lower() == ".zip":
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(path) as zf:
                zf.extractall(tmp)
            return _load_jsonl(_find_events_jsonl(Path(tmp)))
    return _load_jsonl(_find_events_jsonl(path))


def _contained(parent: TraceEvent, child: TraceEvent) -> bool:
    if not parent.is_span or not child.is_span:
        return False
    if parent.thread_id != child.thread_id:
        return False
    return parent.start <= child.start and child.end <= parent.end and parent.index != child.index


def _direct_child_map(spans: list[TraceEvent]) -> dict[int, list[TraceEvent]]:
    by_thread: dict[str, list[TraceEvent]] = {}
    for span in spans:
        by_thread.setdefault(span.thread_id, []).append(span)
    children: dict[int, list[TraceEvent]] = {span.index: [] for span in spans}
    for thread_spans in by_thread.values():
        ordered = sorted(thread_spans, key=lambda e: (e.start, -e.end.timestamp(), e.index))
        stack: list[TraceEvent] = []
        for span in ordered:
            while stack and not _contained(stack[-1], span):
                stack.pop()
            if stack:
                children[stack[-1].index].append(span)
            stack.append(span)
    return children


def analyze_events(events: Iterable[TraceEvent]) -> tuple[dict[str, SpanStats], dict[int, list[TraceEvent]], list[DuplicateDisplayFinding]]:
    spans = [event for event in events if event.is_span]
    children = _direct_child_map(spans)
    stats: dict[str, SpanStats] = {}
    for span in spans:
        duration = float(span.duration_ms or 0.0)
        child_total = sum(float(child.duration_ms or 0.0) for child in children.get(span.index, []))
        exclusive = max(0.0, duration - child_total)
        stats.setdefault(span.name, SpanStats(name=span.name)).add(duration, exclusive)
    findings: list[DuplicateDisplayFinding] = []
    for parent in spans:
        if parent.name != "gui.file_actions.add_file_group":
            continue
        displays = [span for span in spans if span.name == "gui.file_actions.display_molecule_from_tree" and _contained(parent, span)]
        if len(displays) <= 1:
            continue
        durations = tuple(float(span.duration_ms or 0.0) for span in displays)
        findings.append(
            DuplicateDisplayFinding(
                parent_index=parent.index,
                path=str(parent.metadata.get("path") or ""),
                display_count=len(displays),
                total_display_ms=sum(durations),
                durations_ms=durations,
            )
        )
    return stats, children, findings


def _top_rows(stats: Mapping[str, SpanStats], *, sort_key: str, limit: int) -> list[SpanStats]:
    if sort_key == "max":
        key = lambda item: item.max_ms
    elif sort_key == "exclusive":
        key = lambda item: item.exclusive_total_ms
    else:
        key = lambda item: item.total_ms
    return sorted(stats.values(), key=key, reverse=True)[:limit]


def write_summary_csv(stats: Mapping[str, SpanStats], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["name", "count", "total_ms", "exclusive_total_ms", "mean_ms", "min_ms", "max_ms", "p95_ms"],
        )
        writer.writeheader()
        for stat in sorted(stats.values(), key=lambda s: s.total_ms, reverse=True):
            writer.writerow(
                {
                    "name": stat.name,
                    "count": stat.count,
                    "total_ms": f"{stat.total_ms:.6f}",
                    "exclusive_total_ms": f"{stat.exclusive_total_ms:.6f}",
                    "mean_ms": f"{stat.mean_ms:.6f}",
                    "min_ms": f"{stat.min_value_ms:.6f}",
                    "max_ms": f"{stat.max_ms:.6f}",
                    "p95_ms": f"{stat.p95_ms:.6f}",
                }
            )


def render_markdown(events: list[TraceEvent], stats: Mapping[str, SpanStats], findings: list[DuplicateDisplayFinding], *, limit: int = 30) -> str:
    lines: list[str] = []
    spans = [event for event in events if event.is_span]
    lines.append("# Molevia performance trace analysis")
    lines.append("")
    lines.append(f"- Events: {len(events)}")
    lines.append(f"- Spans: {len(spans)}")
    if events:
        lines.append(f"- First event: {min(e.timestamp for e in events).isoformat()}")
        lines.append(f"- Last event: {max(e.timestamp for e in events).isoformat()}")
    lines.append("")

    def table(title: str, rows: list[SpanStats], metric: str) -> None:
        lines.append(f"## {title}")
        lines.append("")
        lines.append("| rank | span | count | total ms | exclusive total ms | mean ms | max ms | p95 ms |")
        lines.append("|---:|---|---:|---:|---:|---:|---:|---:|")
        for i, stat in enumerate(rows, start=1):
            lines.append(
                f"| {i} | `{stat.name}` | {stat.count} | {stat.total_ms:.3f} | "
                f"{stat.exclusive_total_ms:.3f} | {stat.mean_ms:.3f} | {stat.max_ms:.3f} | {stat.p95_ms:.3f} |"
            )
        lines.append("")

    table("Top spans by total time", _top_rows(stats, sort_key="total", limit=limit), "total")
    table("Top spans by maximum single-call time", _top_rows(stats, sort_key="max", limit=limit), "max")
    table("Top spans by estimated exclusive time", _top_rows(stats, sort_key="exclusive", limit=limit), "exclusive")

    lines.append("## Duplicate file-display detection")
    lines.append("")
    if not findings:
        lines.append("No `add_file_group` span contained multiple `display_molecule_from_tree` spans.")
    else:
        lines.append("| add_file_group event | path | display count | total display ms | per-call ms |")
        lines.append("|---:|---|---:|---:|---|")
        for item in findings:
            durations = ", ".join(f"{value:.3f}" for value in item.durations_ms)
            lines.append(
                f"| {item.parent_index} | `{item.path}` | {item.display_count} | {item.total_display_ms:.3f} | {durations} |"
            )
    lines.append("")
    return "\n".join(lines) + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Analyze Molevia performance trace events.")
    parser.add_argument("trace", help="Trace ZIP, session directory, or events.jsonl file.")
    parser.add_argument("--out", default="", help="Markdown report path. Defaults to stdout.")
    parser.add_argument("--csv-out", default="", help="Optional CSV summary path.")
    parser.add_argument("--top", type=int, default=30, help="Number of rows in each Markdown top table.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    events = load_trace_events(args.trace)
    stats, _children, findings = analyze_events(events)
    markdown = render_markdown(events, stats, findings, limit=max(1, int(args.top)))
    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(markdown, encoding="utf-8")
        print(str(out))
    else:
        print(markdown, end="")
    if args.csv_out:
        write_summary_csv(stats, Path(args.csv_out).expanduser())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
