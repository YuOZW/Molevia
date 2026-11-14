from __future__ import annotations

"""Evaluate the beta 1.2.20-1.2.28 startup-improvement completion gate."""

import argparse
import json
import math
from pathlib import Path
from typing import Any, Sequence

DEFAULT_TARGETS = Path(__file__).with_name("startup_plan_completion_targets_1_2_28.json")


class CompletionFinding:
    def __init__(
        self,
        check_id: str,
        category: str,
        status: str,
        actual: object,
        limit: object,
        message: str,
    ) -> None:
        self.check_id = check_id
        self.category = category
        self.status = status
        self.actual = actual
        self.limit = limit
        self.message = message

    def as_dict(self) -> dict[str, object]:
        return {
            "check_id": self.check_id,
            "category": self.category,
            "status": self.status,
            "actual": self.actual,
            "limit": self.limit,
            "message": self.message,
        }


class CompletionResult:
    def __init__(self, overall_status: str, findings: Sequence[CompletionFinding]) -> None:
        self.overall_status = overall_status
        self.findings = list(findings)

    def as_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "overall_status": self.overall_status,
            "check_count": len(self.findings),
            "failure_count": sum(item.status == "fail" for item in self.findings),
            "findings": [item.as_dict() for item in self.findings],
        }


def _number(value: object) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _case_map(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(item.get("case_id") or ""): dict(item)
        for item in summary.get("cases", [])
        if isinstance(item, dict) and str(item.get("case_id") or "")
    }


def evaluate_completion(
    suite_summary: dict[str, Any],
    native_benchmark: dict[str, Any] | None,
    targets: dict[str, Any],
    *,
    tests_passed: bool,
) -> CompletionResult:
    findings: list[CompletionFinding] = []
    cases = _case_map(suite_summary)
    minimum_repetitions = int(targets.get("minimum_repetitions", 3) or 3)

    for case_id_obj in targets.get("required_cases", []):
        case_id = str(case_id_obj)
        case = cases.get(case_id)
        if case is None:
            findings.append(CompletionFinding(case_id, "required_case", "fail", None, "present", "required case is missing"))
            continue
        run_count = int(case.get("run_count", 0) or 0)
        success_count = int(case.get("successful_run_count", 0) or 0)
        failed_count = int(case.get("failed_run_count", max(0, run_count - success_count)) or 0)
        passed = run_count >= minimum_repetitions and success_count == run_count and failed_count == 0
        findings.append(
            CompletionFinding(
                case_id,
                "required_case",
                "pass" if passed else "fail",
                {"runs": run_count, "success": success_count, "failed": failed_count},
                {"minimum_runs": minimum_repetitions, "all_successful": True},
                "required repetitions completed successfully" if passed else "case is incomplete or contains failed runs",
            )
        )

    for raw_rule in targets.get("metric_targets", []):
        if not isinstance(raw_rule, dict):
            continue
        case_id = str(raw_rule.get("case_id") or "")
        metric = str(raw_rule.get("metric") or "")
        check_id = f"{case_id}.{metric}"
        case = cases.get(case_id)
        actual = _number(case.get(metric)) if case else None
        maximum = _number(raw_rule.get("max"))
        minimum = _number(raw_rule.get("min"))
        passed = actual is not None
        conditions: list[str] = []
        if maximum is not None:
            passed = passed and actual <= maximum if actual is not None else False
            conditions.append(f"<= {maximum:g}")
        if minimum is not None:
            passed = passed and actual >= minimum if actual is not None else False
            conditions.append(f">= {minimum:g}")
        label = str(raw_rule.get("label") or check_id)
        findings.append(
            CompletionFinding(
                check_id,
                "performance_target",
                "pass" if passed else "fail",
                actual,
                " and ".join(conditions) or "finite value",
                f"{label}: {'target met' if passed else 'target not met or metric missing'}",
            )
        )

    benchmark_rule = dict(targets.get("native_benchmark", {}) or {})
    gate = native_benchmark.get("gate", {}) if isinstance(native_benchmark, dict) else {}
    warm_speedup = _number(gate.get("warm_speedup")) if isinstance(gate, dict) else None
    minimum_speedup = float(benchmark_rule.get("minimum_warm_speedup", 5.0))
    benchmark_checks = [
        ("native_benchmark.geometry_match", bool(gate.get("geometry_match")), bool(benchmark_rule.get("require_geometry_match", True))),
        ("native_benchmark.native_executed", bool(gate.get("native_executed")), bool(benchmark_rule.get("require_native_execution", True))),
        ("native_benchmark.python_fallback_executed", bool(gate.get("python_fallback_executed")), bool(benchmark_rule.get("require_python_fallback_execution", True))),
    ]
    for check_id, actual, required in benchmark_checks:
        passed = actual or not required
        findings.append(CompletionFinding(check_id, "native_benchmark", "pass" if passed else "fail", actual, required, "native benchmark condition"))
    speedup_passed = warm_speedup is not None and warm_speedup >= minimum_speedup
    findings.append(
        CompletionFinding(
            "native_benchmark.warm_speedup",
            "native_benchmark",
            "pass" if speedup_passed else "fail",
            warm_speedup,
            f">= {minimum_speedup:g}",
            "native warm speedup target",
        )
    )

    require_tests = bool(targets.get("require_correctness_tests", True))
    test_status = "pass" if tests_passed or not require_tests else "fail"
    findings.append(
        CompletionFinding(
            "correctness_tests",
            "correctness",
            test_status,
            bool(tests_passed),
            bool(require_tests),
            "full correctness regression suite passed" if test_status == "pass" else "correctness test evidence is missing or failed",
        )
    )

    overall = "fail" if any(item.status == "fail" for item in findings) else "pass"
    return CompletionResult(overall, findings)


def _fmt(value: object) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.6f}"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def write_completion_reports(markdown_path: Path, json_path: Path, result: CompletionResult) -> None:
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    payload = result.as_dict()
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# Molevia beta 1.2.20-1.2.28 completion report",
        "",
        f"Plan completion status: **{result.overall_status.upper()}**",
        "",
        f"- Checks: {len(result.findings)}",
        f"- Failures: {sum(item.status == 'fail' for item in result.findings)}",
        "",
        "| Check | Category | Actual | Limit | Status |",
        "|---|---|---:|---:|---|",
    ]
    for item in result.findings:
        lines.append(f"| {item.check_id} | {item.category} | {_fmt(item.actual)} | {_fmt(item.limit)} | {item.status} |")
    failures = [item for item in result.findings if item.status == "fail"]
    if failures:
        lines.extend(["", "## Failed checks", ""])
        lines.extend(f"- `{item.check_id}`: {item.message}" for item in failures)
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.expanduser().read_text(encoding="utf-8"))


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check completion of the Molevia beta 1.2.20-1.2.28 startup plan.")
    parser.add_argument("--suite-summary", type=Path, required=True)
    parser.add_argument("--native-benchmark", type=Path, required=True)
    parser.add_argument("--targets", type=Path, default=DEFAULT_TARGETS)
    parser.add_argument("--tests-passed", action="store_true", help="Confirm that the full correctness regression suite passed.")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--json-out", type=Path)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    result = evaluate_completion(
        _load(args.suite_summary),
        _load(args.native_benchmark),
        _load(args.targets),
        tests_passed=bool(args.tests_passed),
    )
    report = args.report or args.suite_summary.with_name("startup_plan_completion_report.md")
    json_out = args.json_out or args.suite_summary.with_name("startup_plan_completion_report.json")
    write_completion_reports(report, json_out, result)
    print(f"startup plan completion: {result.overall_status}")
    print(f"report: {report}")
    return 0 if result.overall_status == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
