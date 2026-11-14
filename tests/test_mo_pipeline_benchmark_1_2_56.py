from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_beta_1_2_56_benchmark_tool_exists_and_exposes_pipeline_stages() -> None:
    path = ROOT / "tools" / "benchmark_mo_pipeline.py"
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    for stage in (
        "basis_prepare",
        "gto_grid",
        "cache_lookup",
        "grid_to_vtk",
        "interpolation",
        "isosurface_positive",
        "isosurface_negative",
        "mesh_smoothing",
        "total_foreground",
    ):
        assert stage in text


def test_beta_1_2_56_benchmark_tool_emits_machine_readable_small_case(tmp_path: Path) -> None:
    out = tmp_path / "mo.json"
    result = subprocess.run(
        [
            sys.executable,
            "tools/benchmark_mo_pipeline.py",
            "--preset",
            "tiny",
            "--repetitions",
            "1",
            "--json-out",
            str(out),
            "--json",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["benchmark"] == "mo_pipeline"
    assert payload["preset"] == "tiny"
    assert payload["native"]["available"] in {True, False}
    assert payload["current"]["gto_grid"]["median_ms"] >= 0.0
    assert payload["current"]["isosurface_positive"]["cells"] > 0
    assert payload["current"]["isosurface_negative"]["cells"] > 0
    assert payload["workflows"]["cached_redisplay"]["grid_recomputed"] is False
    assert payload["workflows"]["isovalue_only_change"]["grid_recomputed"] is False


def test_mo_commit_can_apply_isovalue_in_single_attach_refresh() -> None:
    view_text = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")
    main_text = (ROOT / "molecule_editor" / "gui" / "main_window_mo_analysis.py").read_text(encoding="utf-8")
    assert "def attach_cube(self, cube: Optional[CubeData], *, isovalue: Optional[float] = None)" in view_text
    assert "self.view.attach_cube(cube, isovalue=iso if iso > 0.0 else None)" in main_text
    commit_start = main_text.index('with perf_span("mo.actor_commit")')
    commit_body = main_text[commit_start: main_text.index("self.tabs.setCurrentIndex", commit_start)]
    assert "set_mo_isovalue" not in commit_body


def test_mo_pipeline_trace_contains_final_stage_names() -> None:
    orbital_text = (ROOT / "molecule_editor" / "core" / "orbital_grid.py").read_text(encoding="utf-8")
    fchk_text = (ROOT / "molecule_editor" / "core" / "fchk_visualization.py").read_text(encoding="utf-8")
    main_text = (ROOT / "molecule_editor" / "gui" / "main_window_mo_analysis.py").read_text(encoding="utf-8")
    assert 'perf_span("mo.basis_prepare"' in orbital_text
    assert 'perf_span("mo.grid_to_vtk"' in fchk_text
    assert 'perf_span("mo.interpolate"' in fchk_text
    assert 'perf_event("mo.request"' in main_text
    assert '"mo.total"' in main_text
