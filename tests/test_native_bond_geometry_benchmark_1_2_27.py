from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from molecule_editor.core.models import Atom, Bond, Molecule

ROOT = Path(__file__).resolve().parents[1]


def _load_tool():
    path = ROOT / "tools" / "benchmark_bond_geometry.py"
    spec = importlib.util.spec_from_file_location("benchmark_bond_geometry_1_2_27_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_suite():
    path = ROOT / "tools" / "profile_startup_suite.py"
    spec = importlib.util.spec_from_file_location("profile_startup_suite_1_2_27_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_synthetic_fixture_covers_explicit_orders_and_requested_scale() -> None:
    from molecule_editor.native.bond_geometry_benchmark import build_synthetic_fixture

    fixture = build_synthetic_fixture(10_000)
    assert fixture.bond_count == 10_000
    assert fixture.positions.shape == (20_000, 3)
    assert fixture.pairs.shape == (10_000, 2)
    assert set(np.unique(fixture.orders).tolist()) == {1, 2, 3, 4}
    assert np.count_nonzero(np.linalg.norm(fixture.aromatic_offsets, axis=1)) > 0


def test_python_array_reference_handles_invalid_and_zero_length_bonds() -> None:
    from molecule_editor.rendering.bonds import _make_bond_geometry_arrays_python_from_inputs

    positions = np.asarray([[0, 0, 0], [1.4, 0, 0], [3, 0, 0], [3, 0, 0]], dtype=np.float64)
    pairs = np.asarray([[0, 1], [1, 2], [2, 3], [0, 99]], dtype=np.int64)
    orders = np.asarray([1, 2, 3, 4], dtype=np.int64)
    offsets = np.zeros((4, 3), dtype=np.float64)
    points, cells = _make_bond_geometry_arrays_python_from_inputs(
        positions,
        pairs,
        orders,
        offsets,
        display_mode="Line",
        explicit_orders=True,
    )
    assert points.dtype == np.float32
    assert cells.dtype == np.int64
    assert cells.shape == (6, 3)
    assert np.isfinite(points).all()


def test_renderer_records_backend_segment_count_and_python_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    import molecule_editor.rendering.bonds as bonds

    events: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(bonds, "startup_mark", lambda name, **metadata: events.append((name, metadata)))
    monkeypatch.setattr("molecule_editor.native.native_function_available", lambda name: False)
    monkeypatch.setattr(
        "molecule_editor.native.bond_geometry.native_module",
        lambda: None,
    )
    atoms = [Atom("C", float(index) * 1.4, 0.0, 0.0) for index in range(600)]
    mol = Molecule("fallback", "", atoms, [Bond(index, index + 1, (index % 4) + 1) for index in range(599)])
    _points, cells = bonds._make_bond_geometry_arrays(mol, "Line", "Explicit")
    records = [metadata for name, metadata in events if name == "bond_geometry_segment_count"]
    assert records
    assert records[-1]["backend"] == "python_fallback"
    assert records[-1]["segment_count"] == int(cells.shape[0])


def test_polydata_reuse_records_consumers(monkeypatch: pytest.MonkeyPatch) -> None:
    import molecule_editor.rendering.lod_actors as lod_actors

    events: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(lod_actors, "startup_mark", lambda name, **metadata: events.append((name, metadata)))
    monkeypatch.setattr(lod_actors, "should_reduce_bond_tubes_during_interaction", lambda *args: True)

    class Poly:
        def GetNumberOfLines(self) -> int:
            return 42

    class Actor:
        def SetVisibility(self, value: bool) -> None:
            self.visible = value

    import molecule_editor.rendering.bonds as bonds

    monkeypatch.setattr(bonds, "make_bond_actor_from_polydata", lambda *args, **kwargs: (Actor(), True))
    mol = Molecule("reuse", "", [Atom("C", 0, 0, 0), Atom("C", 1.4, 0, 0)], [Bond(0, 1, 1)])
    actor = lod_actors.build_interactive_bond_lod_actor(
        mol,
        display_mode="Ball-and-stick",
        color_mode="Default",
        style_mode="Default",
        bond_order_display_mode="Explicit",
        source_polydata=Poly(),
        source_n_lines=42,
    )
    assert actor is not None
    records = [metadata for name, metadata in events if name == "bond_geometry_polydata_reused"]
    assert records == [{"consumer": "interactive_lod", "segment_count": 42}]


def test_startup_suite_extracts_native_counts_segments_and_reuse() -> None:
    suite = _load_suite()
    data = {
        "available": True,
        "milestones_seconds": {"finished": 1.0},
        "bond_inference_backend_stats": {
            "call_stats": {
                "build_bond_geometry": {"native": 1, "fallback": 2, "error_fallback": 1}
            },
            "infer_molecule_bonds_backend_counts": {},
        },
        "startup_trace": {
            "events": [
                {
                    "kind": "milestone",
                    "name": "bond_geometry_segment_count",
                    "time_seconds": 0.8,
                    "metadata": {"backend": "native", "segment_count": 12345},
                },
                {
                    "kind": "milestone",
                    "name": "bond_geometry_polydata_reused",
                    "time_seconds": 0.81,
                    "metadata": {"consumer": "interactive_lod", "segment_count": 12345},
                },
                {
                    "kind": "milestone",
                    "name": "full_quality_ready",
                    "time_seconds": 0.9,
                    "metadata": {},
                },
            ],
            "span_summary": {
                "bond_geometry.native": {"count": 1, "total_seconds": 0.01},
                "bond_geometry.python_fallback": {"count": 2, "total_seconds": 0.08},
            },
        },
    }
    metrics = suite.extract_run_metrics(data)
    assert metrics["bond_geometry_native_count"] == 1
    assert metrics["bond_geometry_python_fallback_count"] == 3
    assert metrics["bond_geometry_segment_count"] == 12345
    assert metrics["bond_geometry_polydata_reuse_count"] == 1
    assert metrics["full_quality_ready_seconds"] == pytest.approx(0.9)


def test_benchmark_tool_defines_native_disabled_cold_and_warm_comparisons(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tool = _load_tool()
    calls: list[tuple[str, bool, int]] = []

    def fake_run(*, backend: str, disabled: bool, bond_count: int, warmups: int, repetitions: int):
        calls.append((backend, disabled, warmups))
        return {
            "available": True,
            "backend": backend,
            "native_disabled": disabled,
            "bond_count": bond_count,
            "warmups": warmups,
            "repetitions": repetitions,
            "seconds_median": 0.001 if backend == "native" else 0.010,
            "segment_count": 20_000,
            "call_stats": {"build_bond_geometry": {"native": int(backend == "native"), "fallback": int(disabled)}},
        }

    monkeypatch.setattr(tool, "run_subprocess_case", fake_run)
    payload = tool.run_benchmark_matrix(bond_count=10_000, repetitions=3, minimum_speedup=5.0)
    assert {name for name, _disabled, _warmups in calls} == {"native", "python_fallback"}
    assert any(disabled for _name, disabled, _warmups in calls)
    assert {warmups for _name, _disabled, warmups in calls} == {0, 1}
    assert payload["gate"]["status"] == "pass"
    assert payload["gate"]["warm_speedup"] == pytest.approx(10.0)


def test_release_notes_document_native_geometry_benchmark() -> None:
    notes = (ROOT / "docs" / "releases" / "1.2" / "1.2.27.md").read_text(encoding="utf-8")
    assert "10,000" in notes
    assert "MOLEVIA_DISABLE_NATIVE" in notes
    assert "bond_geometry_segment_count" in notes
    assert "bond_geometry_polydata_reuse_count" in notes
    assert "5" in notes and "speedup" in notes.lower()


def test_full_quality_policy_restores_explicit_bond_rendering_for_large_fixture() -> None:
    from molecule_editor.rendering.large_scene_lod import large_scene_lod_policy

    atoms = [Atom("C", float(index), 0.0, 0.0) for index in range(5_001)]
    bonds = [Bond(index, index + 1, (index % 4) + 1) for index in range(5_000)]
    mol = Molecule("large", "", atoms, bonds, metadata={})
    preview = large_scene_lod_policy(
        mol,
        display_mode="Line",
        bond_order_display_mode="Explicit",
        outline_emphasis_enabled=True,
    )
    assert preview.enabled is True
    assert preview.bond_order_display_mode == "Single"

    mol.metadata["_molevia_large_scene_full_quality"] = True
    full = large_scene_lod_policy(
        mol,
        display_mode="Line",
        bond_order_display_mode="Explicit",
        outline_emphasis_enabled=True,
    )
    assert full.enabled is False
    assert full.reason == "full_quality_requested"
    assert full.bond_order_display_mode == "Explicit"
