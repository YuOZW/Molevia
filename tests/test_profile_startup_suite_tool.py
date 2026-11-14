from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


def _load_module():
    path = Path("tools/profile_startup_suite.py")
    spec = importlib.util.spec_from_file_location("profile_startup_suite_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_manifest_contains_every_measurement_input() -> None:
    mod = _load_module()
    manifest = mod.load_manifest(Path("tools/startup_profile_suite_cases.json"))
    paths = {
        path
        for case in manifest["cases"]
        for path in case.get("paths", [])
    }
    expected = {
        "water.xyz",
        "test_calculation_logs/dummy_50000.xyz",
        "test_calculation_logs/major-cis_EQ.out",
        "test_calculation_logs/monomer_TD.log",
        "test_calculation_logs/opt_TS3_irc_fwd1.out",
        "test_calculation_logs/QP_minor_TS_energy.out",
        "test_calculation_logs/TS12_TMS-QP_all-structures.xyz",
        "test_calculation_logs/1100842.cif",
        "test_calculation_logs/1508067.cif",
        "test_calculation_logs/1515243.cif",
        "test_calculation_logs/all.cif",
        "test_calculation_logs/benzene.fchk",
        "test_calculation_logs/Comp7.fchk",
    }
    assert expected <= paths


def test_latest_inputs_preset_selects_eleven_new_files() -> None:
    mod = _load_module()
    manifest = mod.load_manifest(Path("tools/startup_profile_suite_cases.json"))
    cases = mod.select_cases(manifest, preset="latest-inputs")
    assert len(cases) == 11
    assert all(case["scenario"] == "startup_open" for case in cases)
    assert {case["category"] for case in cases} == {
        "gaussian",
        "xyz_trajectory",
        "cif",
        "fchk",
    }


def test_full_preset_contains_empty_and_both_open_patterns() -> None:
    mod = _load_module()
    manifest = mod.load_manifest(Path("tools/startup_profile_suite_cases.json"))
    cases = mod.select_cases(manifest, preset="full")
    scenarios = {case["scenario"] for case in cases}
    assert scenarios == {"empty", "startup_open", "after_startup_open"}
    assert len(cases) == 18



def test_post_preview_preset_contains_background_and_full_quality_cases() -> None:
    mod = _load_module()
    manifest = mod.load_manifest(Path("tools/startup_profile_suite_cases.json"))
    cases = mod.select_cases(manifest, preset="post-preview")
    assert {case["id"] for case in cases} == {
        "startup_dummy_50000_background",
        "startup_dummy_50000_full_quality",
    }
    background = next(case for case in cases if case["id"].endswith("background"))
    full_quality = next(case for case in cases if case["id"].endswith("full_quality"))
    assert background["wait_for_background_enrichment"] is True
    assert full_quality["wait_for_background_enrichment"] is True
    assert full_quality["request_full_quality"] is True
    assert full_quality["wait_for_full_quality"] is True

def test_build_request_maps_suite_scenarios(tmp_path: Path) -> None:
    mod = _load_module()

    class FakeProfiler:
        @staticmethod
        def build_child_request(**kwargs):
            return kwargs

    sample = tmp_path / "sample.xyz"
    sample.write_text("1\n\nH 0 0 0\n", encoding="utf-8")

    startup = mod.build_request(
        FakeProfiler,
        {"scenario": "startup_open", "paths": [str(sample)]},
        project_root=tmp_path,
        detailed_trace=True,
        file_load_timeout_override=None,
    )
    assert startup["startup_paths"] == [str(sample)]
    assert startup["load_startup_files"] is True
    assert startup["wait_for_file_load"] is True

    after = mod.build_request(
        FakeProfiler,
        {"scenario": "after_startup_open", "paths": [str(sample)]},
        project_root=tmp_path,
        detailed_trace=False,
        file_load_timeout_override=7.0,
    )
    assert after["after_startup_open_paths"] == [str(sample)]
    assert after["file_load_timeout_seconds"] == 7.0
    assert after["detailed_trace"] is False

    empty = mod.build_request(
        FakeProfiler,
        {"scenario": "empty", "paths": []},
        project_root=tmp_path,
        detailed_trace=True,
        file_load_timeout_override=None,
    )
    assert empty["scenario"] == "empty"
    assert "startup_paths" not in empty


def test_extract_and_aggregate_run_metrics() -> None:
    mod = _load_module()
    data = {
        "available": True,
        "child_return_code": 0,
        "milestones_seconds": {
            "main_window_first_events_processed": 0.5,
            "finished": 1.0,
        },
        "durations_seconds": {
            "main_window_class_resolve_started_to_main_window_class_resolved": 0.2,
            "startup_file_load_wait_started_to_startup_file_load_wait_finished": 0.3,
        },
        "startup_trace": {
            "span_summary": {
                "file_dispatcher.reader_call": {"total_seconds": 0.1},
                "gaussian.parse_jobs": {"total_seconds": 0.08},
                "gaussian.single_pass_index": {"total_seconds": 0.03},
                "file_tree.add_file_group": {"total_seconds": 0.05},
                "qvtk_prewarm": {"total_seconds": 0.04},
            },
            "events": [
                {"kind": "span", "name": "file_dispatcher.reader_call", "start_seconds": 0.0, "end_seconds": 0.1},
                {"kind": "span", "name": "gaussian.parse_jobs", "start_seconds": 0.01, "end_seconds": 0.09},
                {"kind": "milestone", "name": "qvtk_prewarm_started", "time_seconds": 0.2},
                {"kind": "milestone", "name": "qvtk_prewarm_finished", "time_seconds": 0.24},
                {"kind": "milestone", "name": "qvtk_prewarm_hit", "time_seconds": 0.3},
            ],
        },
        "loaded_module_count": 500,
        "heavy_modules_loaded": ["vtkmodules"],
        "bond_inference_backend_stats": {
            "infer_molecule_bonds_backend_counts": {"native": 1}
        },
    }
    metrics = mod.extract_run_metrics(data)
    assert metrics["finished_seconds"] == 1.0
    assert metrics["file_load_wait_seconds"] == 0.3
    assert metrics["reader_call_seconds"] == 0.1
    assert metrics["gaussian_parse_jobs_seconds"] == 0.08
    assert metrics["reader_detail_coverage_seconds"] == 0.08
    assert metrics["reader_detail_coverage_ratio"] == pytest.approx(0.8)
    assert metrics["backend_native"] == 1
    assert metrics["qvtk_prewarm_seconds"] == 0.04
    assert metrics["qvtk_prewarm_started_seconds"] == 0.2
    assert metrics["qvtk_prewarm_finished_seconds"] == 0.24
    assert metrics["qvtk_prewarm_hit_count"] == 1

    aggregate = mod.aggregate_case(
        {"id": "case", "label": "Case", "category": "test", "scenario": "startup_open", "paths": ["a"]},
        [
            {"run_index": 1, "metrics": metrics},
            {"run_index": 2, "metrics": {**metrics, "finished_seconds": 2.0}},
            {"run_index": 3, "metrics": {**metrics, "finished_seconds": 3.0}},
        ],
    )
    assert aggregate["successful_run_count"] == 3
    assert aggregate["finished_seconds_median"] == 2.0
    assert aggregate["finished_seconds_min"] == 1.0
    assert aggregate["finished_seconds_max"] == 3.0


def test_write_summary_files(tmp_path: Path) -> None:
    mod = _load_module()
    aggregate = {
        "case_id": "empty",
        "label": "Empty",
        "category": "baseline",
        "scenario": "empty",
        "paths": [],
        "run_count": 1,
        "successful_run_count": 1,
        "failed_run_count": 0,
        "finished_seconds_median": 0.5,
        "first_events_seconds_median": 0.4,
        "file_load_wait_seconds_median": None,
        "reader_call_seconds_median": None,
        "file_tree_add_seconds_median": None,
        "loaded_module_count_median": 400.0,
        "errors": [],
    }
    mod.write_summary_files(
        tmp_path,
        suite_metadata={
            "generated_at_local": "2026-07-11 12:00:00",
            "project_root": "C:/Molevia",
            "preset": "full",
            "repetitions": 1,
            "detailed_trace": True,
            "offscreen": True,
        },
        aggregates=[aggregate],
        run_records=[],
    )
    assert (tmp_path / "suite_summary.json").is_file()
    assert (tmp_path / "suite_summary.csv").is_file()
    assert (tmp_path / "suite_summary.md").is_file()
    parsed = json.loads((tmp_path / "suite_summary.json").read_text(encoding="utf-8"))
    assert parsed["cases"][0]["case_id"] == "empty"
