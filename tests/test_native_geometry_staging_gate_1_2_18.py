from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.native import call_stats, reset_call_stats
from molecule_editor.native.bond_geometry import build_bond_geometry_native

ROOT = Path(__file__).resolve().parents[1]


def _load_gate_module():
    path = ROOT / "tools" / "check_startup_profile_regression.py"
    spec = importlib.util.spec_from_file_location("molevia_startup_gate_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module

def _load_suite_module():
    path = ROOT / "tools" / "profile_startup_suite.py"
    spec = importlib.util.spec_from_file_location("molevia_startup_suite_1_2_18_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_native_geometry_wrapper_normalizes_arrays_and_records_native(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def kernel(pos, pairs, orders, offsets, display_mode, explicit_orders):
        captured.update(
            pos_dtype=pos.dtype,
            pairs_dtype=pairs.dtype,
            orders_dtype=orders.dtype,
            offsets_shape=offsets.shape,
            display_mode=display_mode,
            explicit_orders=explicit_orders,
        )
        return (
            np.asarray([[0, 0, 0], [1, 0, 0]], dtype=np.float64),
            np.asarray([[2, 0, 1]], dtype=np.int32),
        )

    monkeypatch.setattr("molecule_editor.native.bond_geometry.native_module", lambda: SimpleNamespace(build_bond_geometry=kernel))
    reset_call_stats()
    points, cells = build_bond_geometry_native(
        [[0, 0, 0], [1, 0, 0]],
        [[0, 1]],
        [1],
        display_mode="Line",
        explicit_orders=True,
    ) or (None, None)

    assert points is not None and points.dtype == np.float32 and points.flags.c_contiguous
    assert cells is not None and cells.dtype == np.int64 and cells.flags.c_contiguous
    assert captured == {
        "pos_dtype": np.dtype("float64"),
        "pairs_dtype": np.dtype("int64"),
        "orders_dtype": np.dtype("int64"),
        "offsets_shape": (1, 3),
        "display_mode": "Line",
        "explicit_orders": True,
    }
    assert call_stats()["build_bond_geometry"]["native"] == 1


def test_native_geometry_wrapper_falls_back_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("molecule_editor.native.bond_geometry.native_module", lambda: SimpleNamespace())
    reset_call_stats()
    assert build_bond_geometry_native([], [], [], display_mode="Line", explicit_orders=False) is None
    assert call_stats()["build_bond_geometry"]["fallback"] == 1


def test_native_geometry_kernel_is_registered_for_build_and_release() -> None:
    bindings = (ROOT / "native" / "bindings.cpp").read_text(encoding="utf-8")
    header = (ROOT / "native" / "native_common.hpp").read_text(encoding="utf-8")
    setup = (ROOT / "setup.py").read_text(encoding="utf-8")
    release = (ROOT / "tools" / "build_release.py").read_text(encoding="utf-8")
    registry = (ROOT / "molecule_editor" / "native" / "kernels.py").read_text(encoding="utf-8")
    assert "build_bond_geometry" in bindings
    assert "PyObject* build_bond_geometry" in header
    assert "native/bond_geometry_kernels.cpp" in setup
    assert "native/bond_geometry_kernels.cpp" in release
    assert '"bond_geometry"' in registry


def test_compiled_native_geometry_handles_orders_invalid_and_zero_length_when_available() -> None:
    from molecule_editor.native import native_module

    native = native_module()
    if native is None or not callable(getattr(native, "build_bond_geometry", None)):
        pytest.skip("native extension is not built")
    positions = np.asarray(
        [[0.0, 0.0, 0.0], [1.4, 0.0, 0.0], [3.0, 0.0, 0.0], [3.0, 0.0, 0.0]],
        dtype=np.float64,
    )
    pairs = np.asarray([[0, 1], [1, 2], [2, 3], [0, 99]], dtype=np.int64)
    orders = np.asarray([1, 2, 3, 4], dtype=np.int64)
    offsets = np.zeros((4, 3), dtype=np.float64)
    points, cells = native.build_bond_geometry(positions, pairs, orders, offsets, "Line", True)
    points = np.asarray(points)
    cells = np.asarray(cells)
    # 1 single + 2 double + 3 triple; invalid pair is skipped.
    assert points.shape == (12, 3)
    assert cells.shape == (6, 3)
    assert np.all(cells[:, 0] == 2)
    assert np.isfinite(points).all()


def test_native_and_python_rendering_geometry_match_when_gui_dependencies_available() -> None:
    pytest.importorskip("vtkmodules")
    from molecule_editor.native import native_module
    from molecule_editor.rendering.bonds import _make_bond_geometry_arrays_python

    native = native_module()
    if native is None or not callable(getattr(native, "build_bond_geometry", None)):
        pytest.skip("native extension is not built")
    atoms = [
        Atom("C", 0.0, 0.0, 0.0),
        Atom("C", 1.4, 0.0, 0.0),
        Atom("C", 2.8, 0.3, 0.0),
        Atom("C", 4.2, 0.3, 0.0),
        Atom("O", 5.5, 0.5, 0.0),
    ]
    mol = Molecule("orders", "", atoms, [Bond(0, 1, 1), Bond(1, 2, 2), Bond(2, 3, 3), Bond(3, 4, 4)])
    py_points, py_cells = _make_bond_geometry_arrays_python(mol, "Line", "Explicit")
    positions = np.asarray([atom.pos() for atom in atoms], dtype=np.float64)
    pairs = np.asarray([[bond.i, bond.j] for bond in mol.bonds], dtype=np.int64)
    orders = np.asarray([bond.order for bond in mol.bonds], dtype=np.int64)
    from molecule_editor.rendering.bonds import _aromatic_offset_array

    offsets = _aromatic_offset_array(mol, positions, pairs, orders, offset_amount=0.045)
    result = build_bond_geometry_native(
        positions,
        pairs,
        orders,
        display_mode="Line",
        explicit_orders=True,
        aromatic_offsets=offsets,
    )
    assert result is not None
    native_points, native_cells = result
    assert np.array_equal(native_cells, py_cells)
    assert np.allclose(native_points, py_points, atol=1.0e-6)


def test_first_visual_staging_milestone_order(monkeypatch: pytest.MonkeyPatch) -> None:
    import molecule_editor.gui.molecule_view_first_visual as staging

    events: list[str] = []
    monkeypatch.setattr(staging, "startup_mark", lambda name, **metadata: events.append(name))
    monkeypatch.setattr(staging, "startup_call", lambda name, callback, **metadata: callback())

    class Renderer:
        def ResetCamera(self) -> None:
            events.append("reset_camera")

    mol = Molecule("large", "", [Atom("C", 0.0, 0.0, 0.0)], [Bond(0, 0, 1)], metadata={})
    view = SimpleNamespace(
        molecule=mol,
        _large_scene_lod_policy=SimpleNamespace(enabled=True),
        renderer=Renderer(),
        force_arrows_visible=False,
        force_vectors=None,
        dipole_arrow_visible=False,
        dipole_vector=None,
        _build_atoms=lambda: events.append("build_atoms"),
        _build_bonds=lambda: events.append("build_bonds"),
        _build_crystal_cell=lambda: None,
        _build_crystal_overlays=lambda: None,
        _build_selection_highlights=lambda: None,
        _build_labels=lambda: None,
        refresh_mo_display=lambda render=False: None,
        _sync_scene_layers=lambda: None,
        _focus_camera_on_molecule_center=lambda: None,
        _update_zoom_limits=lambda: None,
        _record_full_geometry_refresh_signature=lambda: None,
        _render=lambda: events.append("render"),
    )
    staging.build_scene_with_first_visual_staging(view, reset_camera=True)
    assert events.index("build_atoms") < events.index("first_atoms_visible")
    assert events.index("first_atoms_visible") < events.index("build_bonds")
    assert events.index("build_bonds") < events.index("first_bonds_visible")
    assert events.index("first_bonds_visible") < events.index("first_visual_commit")
    assert "full_quality_ready" not in events
    events.append("background_enrichment_done")

    view._large_scene_lod_policy = SimpleNamespace(enabled=False)
    staging.build_scene_with_first_visual_staging(view, reset_camera=False)
    assert events[-1] == "full_quality_ready"
    assert events.index("first_visual_commit") < events.index("background_enrichment_done")
    assert events.index("background_enrichment_done") < events.index("full_quality_ready")


def test_profile_suite_extracts_first_visual_and_native_geometry_metrics() -> None:
    suite = _load_suite_module()
    data = {
        "available": True,
        "milestones_seconds": {"finished": 1.2, "main_window_first_events_processed": 0.4},
        "startup_trace": {
            "events": [
                {"kind": "milestone", "name": "document_available", "time_seconds": 0.5},
                {"kind": "milestone", "name": "first_atoms_visible", "time_seconds": 0.6},
                {"kind": "milestone", "name": "first_bonds_visible", "time_seconds": 0.7},
                {"kind": "milestone", "name": "first_visual_commit", "time_seconds": 0.71},
                {"kind": "milestone", "name": "background_enrichment_done", "time_seconds": 0.9},
                {"kind": "milestone", "name": "full_quality_ready", "time_seconds": 1.0},
            ],
            "span_summary": {
                "bond_geometry.native": {"total_seconds": 0.012},
                "bond_geometry.python_fallback": {"total_seconds": 0.003},
            },
        },
    }
    metrics = suite.extract_run_metrics(data)
    assert metrics["document_available_seconds"] == pytest.approx(0.5)
    assert metrics["first_visual_commit_seconds"] == pytest.approx(0.71)
    assert metrics["background_enrichment_done_seconds"] == pytest.approx(0.9)
    assert metrics["full_quality_ready_seconds"] == pytest.approx(1.0)
    assert metrics["bond_geometry_native_seconds"] == pytest.approx(0.012)
    assert metrics["bond_geometry_python_fallback_seconds"] == pytest.approx(0.003)


def _summary(value: float, *, success: int = 3) -> dict[str, object]:
    return {
        "schema_version": 2,
        "cases": [
            {
                "case_id": "empty",
                "run_count": 3,
                "successful_run_count": success,
                "first_events_seconds_median": value,
            }
        ],
    }


def test_startup_performance_gate_passes_and_fails_from_fixture_data(tmp_path: Path) -> None:
    gate = _load_gate_module()
    thresholds = {
        "default_max_regression_ratio": 1.10,
        "minimum_success_rate": 1.0,
        "cases": {"empty": {"metrics": {"first_events_seconds_median": {}}}},
    }
    passed = gate.evaluate_startup_regressions(_summary(0.52), _summary(0.50), thresholds)
    failed = gate.evaluate_startup_regressions(_summary(0.60), _summary(0.50), thresholds)
    assert all(item.status == "pass" for item in passed)
    assert any(item.status == "fail" for item in failed)
    report = tmp_path / "report.md"
    gate.write_report(report, failed)
    assert "Failures: 1" in report.read_text(encoding="utf-8")


def test_native_geometry_respects_disable_environment_in_clean_process() -> None:
    code = (
        "import sys; "
        "from molecule_editor.native.bond_geometry import build_bond_geometry_native; "
        "assert build_bond_geometry_native([[0,0,0],[1,0,0]], [[0,1]], [1], "
        "display_mode='Line', explicit_orders=True) is None; "
        "assert 'molecule_editor._molevia_native' not in sys.modules"
    )
    env = dict(__import__('os').environ)
    env["MOLEVIA_DISABLE_NATIVE"] = "1"
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, check=True)


def test_empty_app_import_does_not_load_native_extension_when_gui_available() -> None:
    pytest.importorskip("PySide6")
    code = "import sys; import molecule_editor.app; assert 'molecule_editor._molevia_native' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)


def test_staging_and_polydata_sharing_are_wired_into_application_sources() -> None:
    file_tree = (ROOT / "molecule_editor" / "gui" / "main_window_file_tree.py").read_text(encoding="utf-8")
    view = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")
    lod = (ROOT / "molecule_editor" / "gui" / "molecule_view_large_scene_lod.py").read_text(encoding="utf-8")
    assert '"document_available"' in file_tree
    assert "build_scene_with_first_visual_staging" in view
    assert "source_polydata=self.bond_geometry_polydata" in lod
