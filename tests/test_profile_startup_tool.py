from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_profile_startup_module():
    path = Path("tools/profile_startup.py")
    spec = importlib.util.spec_from_file_location("profile_startup_tool_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_profile_startup_builds_empty_child_request() -> None:
    mod = _load_profile_startup_module()
    request = mod.build_child_request(startup_paths=[], load_startup_files=False)
    assert request["schema_version"] == 4
    assert request["scenario"] == "empty"
    assert request["startup_paths"] == []
    assert request["after_startup_open_paths"] == []
    assert request["load_startup_files"] is False
    assert request["wait_for_file_load"] is False
    assert "vtkmodules" in request["heavy_module_prefixes"]
    assert request["detailed_trace"] is True


def test_profile_startup_builds_startup_open_request_with_normalized_paths(tmp_path: Path) -> None:
    mod = _load_profile_startup_module()
    sample = tmp_path / "water.xyz"
    request = mod.build_child_request(startup_paths=[str(sample)], load_startup_files=True)
    assert request["scenario"] == "startup_open"
    assert request["startup_paths"] == [str(sample)]
    assert request["after_startup_open_paths"] == []
    assert request["load_startup_files"] is True


def test_profile_startup_builds_after_startup_open_request(tmp_path: Path) -> None:
    mod = _load_profile_startup_module()
    sample = tmp_path / "water.xyz"
    request = mod.build_child_request(after_startup_open_paths=[str(sample)], wait_for_file_load=True)
    assert request["scenario"] == "after_startup_open"
    assert request["startup_paths"] == []
    assert request["after_startup_open_paths"] == [str(sample)]
    assert request["load_startup_files"] is False
    assert request["wait_for_file_load"] is True


def test_profile_startup_default_scenario_distinguishes_args_only_and_loading() -> None:
    mod = _load_profile_startup_module()
    assert mod.default_scenario(startup_paths=[], after_startup_open_paths=[], load_startup_files=False) == "empty"
    assert mod.default_scenario(startup_paths=["water.xyz"], after_startup_open_paths=[], load_startup_files=False) == "startup_args_only"
    assert mod.default_scenario(startup_paths=["water.xyz"], after_startup_open_paths=[], load_startup_files=True) == "startup_open"
    assert mod.default_scenario(startup_paths=[], after_startup_open_paths=["water.xyz"], load_startup_files=False) == "after_startup_open"


def test_profile_startup_detects_heavy_module_prefixes() -> None:
    mod = _load_profile_startup_module()
    modules = [
        "json",
        "vtkmodules.vtkRenderingCore",
        "molecule_editor.core.gaussian_log",
        "molecule_editor.core.gaussian_log.sections",
        "molecule_editor.core.document_io",
    ]
    assert mod.matching_heavy_modules(modules) == [
        "molecule_editor.core.gaussian_log",
        "molecule_editor.core.gaussian_log.sections",
        "vtkmodules.vtkRenderingCore",
    ]


def test_profile_startup_summary_includes_error_heavy_count_and_file_open() -> None:
    mod = _load_profile_startup_module()
    summary = mod.format_summary(
        {
            "scenario": "after_startup_open",
            "available": False,
            "error": {"type": "ModuleNotFoundError", "message": "No module named PySide6"},
            "startup_paths": [],
            "after_startup_open_paths": ["water.xyz"],
            "milestones_seconds": {"process_started": 0.0, "failed": 0.1},
            "file_open_invocations": [{"phase": "after_startup", "source": "file_dialog_confirmed", "paths": ["water.xyz"], "returned": True}],
            "file_load_waits": [{"phase": "after_startup", "waited": True, "timed_out": False, "loader_running_after_wait": False}],
            "bond_inference_backend_stats": {
                "native_tracking_module_loaded": True,
                "native_extension_module_loaded": False,
                "infer_molecule_bonds_backend_counts": {
                    "python_pairwise": 1,
                    "native": 0,
                    "scipy_fallback": 0,
                    "native_unavailable_fallback": 0,
                    "native_error_fallback": 0,
                },
            },
            "runtime_snapshots": [
                {"name": "main_window_constructed", "elapsed_seconds": 0.5, "process_cpu_seconds": 0.4, "module_count": 10, "thread_count": 1, "working_set_bytes": 104857600}
            ],
            "module_deltas": [
                {"from": "app_module_imported", "to": "main_window_class_resolved", "new_module_count": 4, "new_heavy_modules": ["vtkmodules.vtkRenderingCore"]}
            ],
            "startup_trace": {
                "event_count": 2,
                "span_summary": {"main_window.vtk_view": {"count": 1, "total_seconds": 0.2, "max_seconds": 0.2}}
            },
            "loaded_module_count": 12,
            "heavy_modules_loaded": ["vtkmodules"],
        }
    )
    assert "scenario: after_startup_open" in summary
    assert "after_startup_open_paths:" in summary
    assert "available: False" in summary
    assert "ModuleNotFoundError" in summary
    assert "phase=after_startup source=file_dialog_confirmed" in summary
    assert "phase=after_startup waited=True timed_out=False" in summary
    assert "bond_inference_backends:" in summary
    assert "python_pairwise: 1" in summary
    assert "native_tracking_module_loaded: True" in summary
    assert "native_extension_module_loaded: False" in summary
    assert "heavy_module_count: 1" in summary
    assert "runtime_snapshots:" in summary
    assert "rss=100.0MiB" in summary
    assert "module_deltas:" in summary
    assert "startup_trace_top_spans:" in summary
    assert "main_window.vtk_view" in summary


def test_profile_startup_parse_args_supports_double_click_style_startup_open() -> None:
    mod = _load_profile_startup_module()
    args = mod.parse_args(["--startup-open", "water.xyz", "--wait-for-file-load", "--summary"])
    assert args.startup_open_paths == ["water.xyz"]
    assert args.open_paths == []
    assert args.load_startup_files is False
    assert args.wait_for_file_load is True
    assert args.summary is True


def test_profile_startup_parse_args_supports_launch_then_open() -> None:
    mod = _load_profile_startup_module()
    args = mod.parse_args(["--after-startup-open", "water.xyz", "--file-load-timeout-seconds", "3", "--summary"])
    assert args.after_startup_open_paths == ["water.xyz"]
    assert args.file_load_timeout_seconds == 3.0
    assert args.summary is True


def test_profile_startup_legacy_open_still_builds_startup_request(tmp_path: Path) -> None:
    mod = _load_profile_startup_module()
    args = mod.parse_args(["--open", "water.xyz", "--load-startup-files", "--summary"])
    request = mod.build_child_request(
        startup_paths=args.open_paths,
        load_startup_files=args.load_startup_files,
    )
    assert request["scenario"] == "startup_open"
    assert request["startup_paths"] == ["water.xyz"]


def test_profile_startup_summary_handles_legacy_bond_stats_shape() -> None:
    mod = _load_profile_startup_module()
    summary = mod.format_summary(
        {
            "scenario": "startup_open",
            "available": True,
            "startup_paths": ["large.xyz"],
            "after_startup_open_paths": [],
            "milestones_seconds": {"process_started": 0.0, "finished": 1.0},
            "bond_inference_backend_stats": {
                "native_tracking_module_loaded": True,
                "native_extension_module_loaded": True,
                "infer_molecule_bonds": {"native": 2, "fallback": 0},
            },
            "loaded_module_count": 42,
            "heavy_modules_loaded": [],
        }
    )

    assert "bond_inference_backends:" in summary
    assert "native: 2" in summary
    assert "native_tracking_module_loaded: True" in summary
    assert "native_extension_module_loaded: True" in summary


def test_profile_startup_can_disable_detailed_trace() -> None:
    mod = _load_profile_startup_module()
    args = mod.parse_args(["--no-detailed-trace", "--summary"])
    request = mod.build_child_request(detailed_trace=args.detailed_trace)
    assert args.detailed_trace is False
    assert request["detailed_trace"] is False
