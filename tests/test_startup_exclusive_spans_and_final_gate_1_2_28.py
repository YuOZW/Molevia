from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_startup_trace_computes_inclusive_child_union_and_exclusive_times() -> None:
    trace = _load("molecule_editor/core/startup_trace.py", "startup_trace_1_2_28_test")
    events = [
        {
            "kind": "span",
            "name": "parent",
            "span_id": "p",
            "parent_span_id": "",
            "start_seconds": 0.0,
            "end_seconds": 10.0,
            "duration_seconds": 10.0,
            "thread_id": 1,
            "thread_name": "MainThread",
            "depth": 0,
            "parent": "",
            "metadata": {},
        },
        {
            "kind": "span",
            "name": "child_a",
            "span_id": "a",
            "parent_span_id": "p",
            "start_seconds": 1.0,
            "end_seconds": 4.0,
            "duration_seconds": 3.0,
            "thread_id": 1,
            "thread_name": "MainThread",
            "depth": 1,
            "parent": "parent",
            "metadata": {},
        },
        {
            "kind": "span",
            "name": "child_b",
            "span_id": "b",
            "parent_span_id": "p",
            "start_seconds": 3.0,
            "end_seconds": 6.0,
            "duration_seconds": 3.0,
            "thread_id": 1,
            "thread_name": "MainThread",
            "depth": 1,
            "parent": "parent",
            "metadata": {},
        },
        {
            "kind": "span",
            "name": "grandchild",
            "span_id": "g",
            "parent_span_id": "a",
            "start_seconds": 2.0,
            "end_seconds": 3.0,
            "duration_seconds": 1.0,
            "thread_id": 1,
            "thread_name": "MainThread",
            "depth": 2,
            "parent": "child_a",
            "metadata": {},
        },
    ]
    annotated = trace.annotate_startup_span_timings(events)
    by_name = {event["name"]: event for event in annotated}
    assert by_name["parent"]["inclusive_seconds"] == pytest.approx(10.0)
    assert by_name["parent"]["child_union_seconds"] == pytest.approx(5.0)
    assert by_name["parent"]["exclusive_seconds"] == pytest.approx(5.0)
    assert by_name["child_a"]["child_union_seconds"] == pytest.approx(1.0)
    assert by_name["child_a"]["exclusive_seconds"] == pytest.approx(2.0)

    summary = trace.summarize_startup_spans(annotated)
    assert summary["parent"]["total_seconds"] == pytest.approx(10.0)
    assert summary["parent"]["inclusive_total_seconds"] == pytest.approx(10.0)
    assert summary["parent"]["child_union_total_seconds"] == pytest.approx(5.0)
    assert summary["parent"]["exclusive_total_seconds"] == pytest.approx(5.0)


def test_profile_suite_prefers_exclusive_time_and_preserves_inclusive_time(tmp_path: Path) -> None:
    suite = _load("tools/profile_startup_suite.py", "profile_startup_suite_1_2_28_test")
    data = {
        "available": True,
        "child_return_code": 0,
        "milestones_seconds": {"finished": 1.0, "main_window_first_events_processed": 0.4},
        "startup_trace": {
            "events": [],
            "span_summary": {
                "file_dispatcher.reader_call": {
                    "total_seconds": 0.50,
                    "inclusive_total_seconds": 0.50,
                    "child_union_total_seconds": 0.35,
                    "exclusive_total_seconds": 0.15,
                },
                "file_tree.add_file_group": {
                    "total_seconds": 0.80,
                    "inclusive_total_seconds": 0.80,
                    "child_union_total_seconds": 0.60,
                    "exclusive_total_seconds": 0.20,
                },
                "file_open.async_result": {
                    "total_seconds": 1.00,
                    "inclusive_total_seconds": 1.00,
                    "child_union_total_seconds": 0.75,
                    "exclusive_total_seconds": 0.25,
                },
                "file_open.display_molecule": {
                    "total_seconds": 0.70,
                    "inclusive_total_seconds": 0.70,
                    "child_union_total_seconds": 0.55,
                    "exclusive_total_seconds": 0.15,
                },
                "lazy_molecule_view.ensure_view_total": {
                    "total_seconds": 0.60,
                    "inclusive_total_seconds": 0.60,
                    "child_union_total_seconds": 0.50,
                    "exclusive_total_seconds": 0.10,
                },
                "molecule_view.set_molecule": {
                    "total_seconds": 0.55,
                    "inclusive_total_seconds": 0.55,
                    "child_union_total_seconds": 0.45,
                    "exclusive_total_seconds": 0.10,
                },
                "tool_area.update_after_open": {
                    "total_seconds": 0.12,
                    "inclusive_total_seconds": 0.12,
                    "child_union_total_seconds": 0.07,
                    "exclusive_total_seconds": 0.05,
                },
            },
        },
    }
    metrics = suite.extract_run_metrics(data)
    assert metrics["reader_call_seconds"] == pytest.approx(0.15)
    assert metrics["reader_call_inclusive_seconds"] == pytest.approx(0.50)
    assert metrics["reader_call_child_union_seconds"] == pytest.approx(0.35)
    assert metrics["reader_call_exclusive_seconds"] == pytest.approx(0.15)
    assert metrics["file_tree_add_seconds"] == pytest.approx(0.20)
    assert metrics["file_open_async_result_exclusive_seconds"] == pytest.approx(0.25)
    assert metrics["display_molecule_exclusive_seconds"] == pytest.approx(0.15)
    assert metrics["ensure_view_exclusive_seconds"] == pytest.approx(0.10)
    assert metrics["set_molecule_exclusive_seconds"] == pytest.approx(0.10)
    assert metrics["tool_area_update_after_open_seconds"] == pytest.approx(0.05)

    aggregate = suite.aggregate_case(
        {"id": "case", "label": "Case", "category": "test", "scenario": "startup_open", "paths": []},
        [{"run_index": 1, "metrics": metrics}],
    )
    suite.write_summary_files(
        tmp_path,
        suite_metadata={
            "generated_at_local": "2026-07-20 12:00:00",
            "project_root": str(ROOT),
            "preset": "full",
            "repetitions": 1,
            "detailed_trace": True,
            "offscreen": True,
        },
        aggregates=[aggregate],
        run_records=[],
    )
    markdown = (tmp_path / "suite_summary.md").read_text(encoding="utf-8")
    assert "Exclusive span breakdown" in markdown
    assert "Reader excl." in markdown
    csv_text = (tmp_path / "suite_summary.csv").read_text(encoding="utf-8-sig")
    assert "reader_call_exclusive_seconds_median" in csv_text
    assert "file_tree_add_inclusive_seconds_median" in csv_text


def _completion_summary() -> dict[str, object]:
    cases = []
    case_ids = [
        "empty", "startup_water", "after_water", "startup_dummy_50000", "after_dummy_50000",
        "startup_dummy_50000_background", "startup_dummy_50000_full_quality",
        "startup_gaussian_major_cis", "startup_gaussian_monomer_td", "startup_gaussian_irc",
        "startup_gaussian_qp_energy", "startup_xyz_multiframe", "startup_cif_1100842",
        "startup_cif_1508067", "startup_cif_1515243", "startup_cif_all",
        "startup_fchk_benzene", "startup_fchk_comp7",
    ]
    for case_id in case_ids:
        case = {
            "case_id": case_id,
            "run_count": 3,
            "successful_run_count": 3,
            "failed_run_count": 0,
            "finished_seconds_median": 0.8,
            "first_events_seconds_median": 0.55,
            "first_visual_commit_seconds_median": 1.4,
            "background_enrichment_done_seconds_median": 1.8,
            "reader_call_seconds_median": 0.02,
            "reader_call_inclusive_seconds_median": 0.10,
            "bond_geometry_native_count_median": 1,
        }
        cases.append(case)
    return {"schema_version": 3, "repetitions": 3, "cases": cases}


def _benchmark() -> dict[str, object]:
    return {
        "schema_version": 1,
        "gate": {
            "status": "pass",
            "geometry_match": True,
            "native_executed": True,
            "python_fallback_executed": True,
            "warm_speedup": 8.0,
        },
    }


def test_final_completion_gate_checks_targets_native_benchmark_and_test_evidence(tmp_path: Path) -> None:
    gate = _load("tools/check_startup_plan_completion.py", "startup_completion_1_2_28_test")
    targets = json.loads((ROOT / "tools/startup_plan_completion_targets_1_2_28.json").read_text(encoding="utf-8"))
    passed = gate.evaluate_completion(
        _completion_summary(),
        _benchmark(),
        targets,
        tests_passed=True,
    )
    assert passed.overall_status == "pass"
    assert not [item for item in passed.findings if item.status == "fail"]

    failed_summary = _completion_summary()
    case = next(item for item in failed_summary["cases"] if item["case_id"] == "startup_fchk_comp7")
    case["reader_call_inclusive_seconds_median"] = 0.30
    failed = gate.evaluate_completion(failed_summary, _benchmark(), targets, tests_passed=False)
    assert failed.overall_status == "fail"
    assert any(item.check_id == "startup_fchk_comp7.reader_call_inclusive_seconds_median" and item.status == "fail" for item in failed.findings)
    assert any(item.check_id == "correctness_tests" and item.status == "fail" for item in failed.findings)

    report = tmp_path / "completion.md"
    payload = tmp_path / "completion.json"
    gate.write_completion_reports(report, payload, failed)
    assert "Plan completion status: **FAIL**" in report.read_text(encoding="utf-8")
    assert json.loads(payload.read_text(encoding="utf-8"))["overall_status"] == "fail"


def test_repository_preserves_beta_1_2_28_release_notes() -> None:
    notes = ROOT / "docs" / "releases" / "1.2" / "1.2.28.md"
    assert notes.is_file()
    text = notes.read_text(encoding="utf-8")
    assert "exclusive" in text.lower()
    assert "completion" in text.lower()
