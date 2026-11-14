from __future__ import annotations

"""Profile startup import bottlenecks with Python's ``-X importtime``.

Run this in the same environment used to launch the GUI:

    python tools/import_profile.py --summary

Save JSON and raw ``importtime`` output for later comparison:

    python tools/import_profile.py --top 50 --json-out import_profile.json --raw-out importtime.log
"""

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


_IMPORTTIME_LINE_RE = re.compile(r"^import time:\s*(\d+)\s*\|\s*(\d+)\s*\|\s?(.*)$")
_IMPORTTIME_HEADER_TEXT = "import time: self [us] | cumulative | imported package"


def ensure_project_root_on_path() -> Path:
    """Make ``python tools/import_profile.py`` work from any cwd."""

    root = Path(__file__).resolve().parents[1]
    root_text = str(root)
    if root_text not in sys.path:
        sys.path.insert(0, root_text)
    return root


ensure_project_root_on_path()


@dataclass(frozen=True)
class ImportTimeEvent:
    module: str
    self_us: int
    cumulative_us: int
    depth: int


@dataclass(frozen=True)
class ImportTimeRunResult:
    command: list[str]
    stderr_text: str
    timed_out: bool
    return_code: int | None


def parse_importtime_output(text: str) -> tuple[list[ImportTimeEvent], int]:
    """Parse ``python -X importtime`` stderr output."""

    events: list[ImportTimeEvent] = []
    unparsed = 0
    for line in text.splitlines():
        if not line.startswith("import time:"):
            continue
        if line.strip() == _IMPORTTIME_HEADER_TEXT:
            continue
        match = _IMPORTTIME_LINE_RE.match(line)
        if match is None:
            unparsed += 1
            continue
        self_us = int(match.group(1))
        cumulative_us = int(match.group(2))
        module_field = match.group(3).rstrip()
        if not module_field:
            unparsed += 1
            continue
        leading_spaces = len(module_field) - len(module_field.lstrip(" "))
        depth = leading_spaces // 2
        module = module_field.lstrip(" ")
        events.append(
            ImportTimeEvent(
                module=module,
                self_us=self_us,
                cumulative_us=cumulative_us,
                depth=depth,
            )
        )
    return events, unparsed


def _event_to_json_row(event: ImportTimeEvent) -> dict[str, str | int | float]:
    return {
        "module": event.module,
        "self_ms": round(event.self_us / 1000.0, 3),
        "cumulative_ms": round(event.cumulative_us / 1000.0, 3),
        "depth": event.depth,
    }


def _rank_events(events: Sequence[ImportTimeEvent], top: int, *, by: str) -> list[dict[str, str | int | float]]:
    if by == "self":
        ranked = sorted(events, key=lambda item: (-item.self_us, -item.cumulative_us, item.module))
    elif by == "cumulative":
        ranked = sorted(events, key=lambda item: (-item.cumulative_us, -item.self_us, item.module))
    else:  # pragma: no cover - guarded by callers
        raise ValueError(f"Unsupported rank key: {by}")
    return [_event_to_json_row(event) for event in ranked[: max(0, top)]]


def build_importtime_command(*, script: str | None, module: str | None) -> tuple[str, str, list[str]]:
    """Create ``-X importtime`` command for the selected target."""

    if module:
        code = f"import importlib; importlib.import_module({module!r})"
        return "module", module, [sys.executable, "-X", "importtime", "-c", code]
    target_script = script or "main.py"
    return "script", target_script, [sys.executable, "-X", "importtime", target_script]


def run_importtime_command(
    command: Sequence[str],
    *,
    timeout_seconds: float,
    cwd: Path,
    offscreen: bool,
) -> ImportTimeRunResult:
    env = os.environ.copy()
    if offscreen:
        env.setdefault("QT_QPA_PLATFORM", "offscreen")

    process = subprocess.Popen(
        list(command),
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    timed_out = False
    try:
        _stdout_text, stderr_text = process.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        _stdout_text, stderr_text = process.communicate()

    return ImportTimeRunResult(
        command=list(command),
        stderr_text=stderr_text,
        timed_out=timed_out,
        return_code=process.returncode,
    )


def build_report(
    *,
    target_kind: str,
    target: str,
    timeout_seconds: float,
    run_result: ImportTimeRunResult,
    top: int,
) -> dict[str, object]:
    events, unparsed_count = parse_importtime_output(run_result.stderr_text)
    return {
        "target_kind": target_kind,
        "target": target,
        "command": run_result.command,
        "timeout_seconds": timeout_seconds,
        "timed_out": run_result.timed_out,
        "return_code": run_result.return_code,
        "event_count": len(events),
        "unparsed_line_count": unparsed_count,
        "top_by_self_ms": _rank_events(events, top, by="self"),
        "top_by_cumulative_ms": _rank_events(events, top, by="cumulative"),
    }


def format_summary(data: dict[str, object]) -> str:
    lines: list[str] = []
    lines.append(f"target_kind: {data['target_kind']}")
    lines.append(f"target: {data['target']}")
    lines.append(f"command: {' '.join(data['command'])}")
    lines.append(f"timeout_seconds: {data['timeout_seconds']}")
    lines.append(f"timed_out: {data['timed_out']}")
    lines.append(f"return_code: {data['return_code']}")
    lines.append(f"event_count: {data['event_count']}")
    lines.append(f"unparsed_line_count: {data['unparsed_line_count']}")
    lines.append("top_by_self_ms:")
    for row in data["top_by_self_ms"]:
        lines.append(
            f"  {row['self_ms']:8.3f} ms self | {row['cumulative_ms']:8.3f} ms cum | d={row['depth']:>2} | {row['module']}"
        )
    lines.append("top_by_cumulative_ms:")
    for row in data["top_by_cumulative_ms"]:
        lines.append(
            f"  {row['self_ms']:8.3f} ms self | {row['cumulative_ms']:8.3f} ms cum | d={row['depth']:>2} | {row['module']}"
        )
    return "\n".join(lines)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    def _positive_float(value: str) -> float:
        parsed = float(value)
        if parsed <= 0:
            raise argparse.ArgumentTypeError("must be > 0")
        return parsed

    parser = argparse.ArgumentParser(description="Profile startup import bottlenecks using -X importtime.")
    target_group = parser.add_mutually_exclusive_group()
    target_group.add_argument("--script", default="main.py", help="Script path to execute with -X importtime.")
    target_group.add_argument("--module", help="Module to import via importlib.import_module().")
    parser.add_argument(
        "--timeout-seconds",
        type=_positive_float,
        default=8.0,
        help="Kill child process after this timeout.",
    )
    parser.add_argument("--top", type=int, default=30, help="Number of top rows in each ranking.")
    parser.add_argument("--summary", action="store_true", help="Print compact text summary instead of JSON.")
    parser.add_argument("--json-out", help="Optional path to write JSON output.")
    parser.add_argument("--raw-out", help="Optional path to write raw -X importtime stderr output.")
    parser.add_argument(
        "--offscreen",
        dest="offscreen",
        action="store_true",
        default=True,
        help="Set QT_QPA_PLATFORM=offscreen if not already set (default).",
    )
    parser.add_argument(
        "--no-offscreen",
        dest="offscreen",
        action="store_false",
        help="Do not set QT_QPA_PLATFORM=offscreen automatically.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    project_root = ensure_project_root_on_path()
    target_kind, target, command = build_importtime_command(script=args.script, module=args.module)
    run_result = run_importtime_command(
        command,
        timeout_seconds=float(args.timeout_seconds),
        cwd=project_root,
        offscreen=bool(args.offscreen),
    )
    report = build_report(
        target_kind=target_kind,
        target=target,
        timeout_seconds=float(args.timeout_seconds),
        run_result=run_result,
        top=int(args.top),
    )
    json_text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.summary:
        print(format_summary(report))
    else:
        print(json_text)

    if args.json_out:
        Path(args.json_out).write_text(json_text + "\n", encoding="utf-8")
    if args.raw_out:
        Path(args.raw_out).write_text(run_result.stderr_text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
