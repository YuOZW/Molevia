from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

DEFAULT_THRESHOLDS = Path(__file__).with_name("startup_performance_thresholds.json")


@dataclass(frozen=True)
class RegressionFinding:
    case_id: str
    metric: str
    baseline: float | None
    current: float | None
    limit: float | None
    status: str
    message: str


def _number(value: object) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _case_map(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(case.get("case_id")): dict(case) for case in summary.get("cases", [])}


def evaluate_startup_regressions(
    current: dict[str, Any],
    baseline: dict[str, Any],
    thresholds: dict[str, Any],
) -> list[RegressionFinding]:
    current_cases = _case_map(current)
    baseline_cases = _case_map(baseline)
    default_ratio = float(thresholds.get("default_max_regression_ratio", 1.15))
    default_success_rate = float(thresholds.get("minimum_success_rate", 1.0))
    case_rules = thresholds.get("cases", {}) or {}
    findings: list[RegressionFinding] = []

    for case_id, base_case in baseline_cases.items():
        rule = dict(case_rules.get(case_id, {}) or {})
        if rule.get("enabled", True) is False:
            continue
        current_case = current_cases.get(case_id)
        if current_case is None:
            findings.append(RegressionFinding(case_id, "case", None, None, None, "fail", "current summary is missing the case"))
            continue
        run_count = int(current_case.get("run_count", 0) or 0)
        success_count = int(current_case.get("successful_run_count", 0) or 0)
        success_rate = success_count / run_count if run_count else 0.0
        if success_rate < float(rule.get("minimum_success_rate", default_success_rate)):
            findings.append(
                RegressionFinding(case_id, "successful_run_count", float(base_case.get("successful_run_count", 0) or 0), float(success_count), float(run_count), "fail", f"success rate {success_rate:.1%} is below threshold")
            )
        metric_rules = rule.get("metrics", {}) or {}
        for metric, metric_rule_obj in metric_rules.items():
            metric_rule = dict(metric_rule_obj or {})
            base_value = _number(base_case.get(metric))
            current_value = _number(current_case.get(metric))
            if base_value is None or current_value is None:
                findings.append(RegressionFinding(case_id, metric, base_value, current_value, None, "fail", "metric is missing or non-finite"))
                continue
            ratio = float(metric_rule.get("max_regression_ratio", default_ratio))
            additive = float(metric_rule.get("max_regression_seconds", 0.0))
            limit = base_value * ratio + additive
            absolute_max = _number(metric_rule.get("absolute_max"))
            if absolute_max is not None:
                limit = min(limit, absolute_max)
            status = "pass" if current_value <= limit else "fail"
            findings.append(
                RegressionFinding(
                    case_id,
                    metric,
                    base_value,
                    current_value,
                    limit,
                    status,
                    f"{current_value:.6f}s {'<=' if status == 'pass' else '>'} {limit:.6f}s",
                )
            )
    return findings


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_report(path: Path, findings: Sequence[RegressionFinding]) -> None:
    failed = [item for item in findings if item.status != "pass"]
    lines = [
        "# Molevia startup performance regression report",
        "",
        f"- Checks: {len(findings)}",
        f"- Failures: {len(failed)}",
        "",
        "| Case | Metric | Baseline | Current | Limit | Status |",
        "|---|---|---:|---:|---:|---|",
    ]
    for item in findings:
        def fmt(value: float | None) -> str:
            return "—" if value is None else f"{value:.6f}"
        lines.append(
            f"| {item.case_id} | {item.metric} | {fmt(item.baseline)} | {fmt(item.current)} | {fmt(item.limit)} | {item.status} |"
        )
    if failed:
        lines.extend(["", "## Failures", ""])
        lines.extend(f"- `{item.case_id}.{item.metric}`: {item.message}" for item in failed)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare Molevia startup suite summaries and fail on regressions.")
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--thresholds", type=Path, default=DEFAULT_THRESHOLDS)
    parser.add_argument("--report", type=Path)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    findings = evaluate_startup_regressions(_load(args.current), _load(args.baseline), _load(args.thresholds))
    report = args.report or args.current.with_name("startup_regression_report.md")
    write_report(report, findings)
    failures = [item for item in findings if item.status != "pass"]
    print(f"startup performance checks: {len(findings)}, failures: {len(failures)}")
    print(f"report: {report}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
