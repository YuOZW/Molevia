from __future__ import annotations

import sys
from pathlib import Path

from tools.import_profile import (
    ImportTimeRunResult,
    build_importtime_command,
    build_report,
    ensure_project_root_on_path,
    parse_importtime_output,
    run_importtime_command,
)


def test_import_profile_adds_project_root_to_sys_path() -> None:
    root = ensure_project_root_on_path()
    assert root == Path(__file__).resolve().parents[1]


def test_parse_importtime_output_supports_indented_module_lines() -> None:
    raw = "\n".join(
        (
            "import time: self [us] | cumulative | imported package",
            "import time:       12 |         12 | _io",
            "import time:       23 |         45 |   encodings.aliases",
            "import time:       33 |         78 | encodings",
        )
    )
    events, unparsed = parse_importtime_output(raw)
    assert unparsed == 0
    assert len(events) == 3
    assert events[0].module == "_io"
    assert events[0].depth == 0
    assert events[1].module == "encodings.aliases"
    assert events[1].depth == 1
    assert events[2].module == "encodings"
    assert events[2].cumulative_us == 78


def test_build_report_ranks_by_self_and_cumulative() -> None:
    raw = "\n".join(
        (
            "import time: self [us] | cumulative | imported package",
            "import time:       90 |        100 | alpha",
            "import time:       10 |        300 |   beta",
            "import time:       70 |         80 | gamma",
        )
    )
    run_result = ImportTimeRunResult(
        command=["python", "-X", "importtime", "main.py"],
        stderr_text=raw,
        timed_out=False,
        return_code=0,
    )
    report = build_report(
        target_kind="script",
        target="main.py",
        timeout_seconds=8.0,
        run_result=run_result,
        top=2,
    )
    self_top = report["top_by_self_ms"]
    cumulative_top = report["top_by_cumulative_ms"]
    assert isinstance(self_top, list)
    assert isinstance(cumulative_top, list)
    assert self_top[0]["module"] == "alpha"
    assert self_top[1]["module"] == "gamma"
    assert cumulative_top[0]["module"] == "beta"
    assert cumulative_top[1]["module"] == "alpha"


def test_profile_report_has_required_json_keys() -> None:
    target_kind, target, command = build_importtime_command(script=None, module="math")
    run_result = run_importtime_command(
        command,
        timeout_seconds=5.0,
        cwd=ensure_project_root_on_path(),
        offscreen=False,
    )
    report = build_report(
        target_kind=target_kind,
        target=target,
        timeout_seconds=5.0,
        run_result=run_result,
        top=5,
    )
    required_keys = {
        "target_kind",
        "target",
        "command",
        "timeout_seconds",
        "timed_out",
        "return_code",
        "event_count",
        "unparsed_line_count",
        "top_by_self_ms",
        "top_by_cumulative_ms",
    }
    assert required_keys.issubset(report.keys())
    assert report["target_kind"] == "module"
    assert report["target"] == "math"
    assert isinstance(report["event_count"], int)
    assert isinstance(report["top_by_self_ms"], list)
    assert isinstance(report["top_by_cumulative_ms"], list)


def test_timeout_marks_report_and_keeps_partial_import_events(tmp_path: Path) -> None:
    script = tmp_path / "sleepy.py"
    script.write_text("import math\nimport time\ntime.sleep(10)\n", encoding="utf-8")
    command = [sys.executable, "-X", "importtime", str(script)]
    run_result = run_importtime_command(
        command,
        timeout_seconds=0.1,
        cwd=tmp_path,
        offscreen=False,
    )
    report = build_report(
        target_kind="script",
        target=str(script),
        timeout_seconds=0.1,
        run_result=run_result,
        top=5,
    )
    assert report["timed_out"] is True
    assert isinstance(report["event_count"], int)
    assert report["event_count"] >= 1
