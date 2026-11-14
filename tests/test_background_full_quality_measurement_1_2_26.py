from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from molecule_editor.core.bond_order_inference import BOND_ORDER_INFERENCE_PENDING_KEY
from molecule_editor.core.geometry_stats import geometry_revision
from molecule_editor.core.models import Atom, Bond, Molecule

ROOT = Path(__file__).resolve().parents[1]


def _load_module(relative: str, name: str):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _mol() -> Molecule:
    return Molecule(
        name="large",
        path="large.xyz",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.2, 0.0, 0.0)],
        bonds=[Bond(0, 1, 1)],
        source_format="xyz",
        metadata={BOND_ORDER_INFERENCE_PENDING_KEY: True},
    )


def test_profile_request_and_cli_support_background_and_full_quality_waits() -> None:
    profile = _load_module("tools/profile_startup.py", "profile_startup_1_2_26_test")
    request = profile.build_child_request(
        startup_paths=["large.xyz"],
        load_startup_files=True,
        wait_for_file_load=True,
        wait_for_background_enrichment=True,
        wait_for_full_quality=True,
        request_full_quality=True,
        background_timeout_seconds=12.5,
    )
    assert request["wait_for_background_enrichment"] is True
    assert request["wait_for_full_quality"] is True
    assert request["request_full_quality"] is True
    assert request["background_timeout_seconds"] == 12.5

    args = profile.parse_args(
        [
            "--startup-open",
            "large.xyz",
            "--wait-for-background-enrichment",
            "--request-full-quality",
            "--wait-for-full-quality",
            "--background-timeout-seconds",
            "7",
        ]
    )
    assert args.wait_for_background_enrichment is True
    assert args.request_full_quality is True
    assert args.wait_for_full_quality is True
    assert args.background_timeout_seconds == 7.0


def test_suite_request_carries_case_measurement_options(tmp_path: Path) -> None:
    suite = _load_module("tools/profile_startup_suite.py", "profile_startup_suite_1_2_26_test")

    class FakeProfiler:
        @staticmethod
        def build_child_request(**kwargs):
            return kwargs

    sample = tmp_path / "large.xyz"
    sample.write_text("0\nlarge\n", encoding="utf-8")
    request = suite.build_request(
        FakeProfiler,
        {
            "scenario": "startup_open",
            "paths": [str(sample)],
            "wait_for_background_enrichment": True,
            "wait_for_full_quality": True,
            "request_full_quality": True,
            "background_timeout_seconds": 8.0,
        },
        project_root=tmp_path,
        detailed_trace=True,
        file_load_timeout_override=None,
        background_timeout_override=None,
    )
    assert request["wait_for_background_enrichment"] is True
    assert request["wait_for_full_quality"] is True
    assert request["request_full_quality"] is True
    assert request["background_timeout_seconds"] == 8.0


def test_suite_extracts_post_preview_durations_cpu_discard_and_ui_latency() -> None:
    suite = _load_module("tools/profile_startup_suite.py", "profile_startup_suite_metrics_1_2_26_test")
    data = {
        "available": True,
        "child_return_code": 0,
        "milestones_seconds": {"finished": 2.0},
        "startup_trace": {
            "span_summary": {},
            "events": [
                {"kind": "milestone", "name": "first_visual_commit", "time_seconds": 0.5, "metadata": {}},
                {"kind": "milestone", "name": "background_enrichment_started", "time_seconds": 0.6, "metadata": {}},
                {
                    "kind": "milestone",
                    "name": "background_enrichment_done",
                    "time_seconds": 1.2,
                    "metadata": {"background_cpu_seconds": 0.42},
                },
                {"kind": "milestone", "name": "background_enrichment_discarded", "time_seconds": 1.1, "metadata": {"reason": "stale"}},
                {"kind": "milestone", "name": "full_quality_requested", "time_seconds": 1.3, "metadata": {}},
                {"kind": "milestone", "name": "full_quality_started", "time_seconds": 1.31, "metadata": {}},
                {"kind": "milestone", "name": "full_quality_ready", "time_seconds": 1.8, "metadata": {}},
            ],
        },
        "background_waits": [
            {"phase": "background_enrichment", "ui_event_loop_gap_p95_ms": 4.5, "ui_event_processing_max_ms": 2.0}
        ],
        "loaded_module_count": 1,
        "heavy_modules_loaded": [],
    }
    metrics = suite.extract_run_metrics(data)
    assert metrics["first_visual_to_background_done_seconds"] == pytest.approx(0.7)
    assert metrics["process_start_to_background_done_seconds"] == pytest.approx(1.2)
    assert metrics["full_quality_request_to_ready_seconds"] == pytest.approx(0.5)
    assert metrics["background_enrichment_cpu_seconds"] == pytest.approx(0.42)
    assert metrics["background_enrichment_discarded_count"] == 1
    assert metrics["background_ui_event_latency_ms"] == pytest.approx(4.5)


def test_full_quality_request_emits_requested_started_then_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    import molecule_editor.gui.molecule_view_first_visual as first_visual
    import molecule_editor.gui.molecule_view_large_scene_lod as large_lod

    events: list[str] = []
    monkeypatch.setattr(large_lod, "startup_mark", lambda name, **metadata: events.append(name))
    monkeypatch.setattr(first_visual, "startup_mark", lambda name, **metadata: events.append(name))
    monkeypatch.setattr(first_visual, "startup_call", lambda name, callback, **metadata: callback())

    mol = _mol()

    class View(large_lod.LargeSceneRenderLodMixin):
        molecule = mol

        def refresh_scene(self, *, reset_camera: bool) -> None:
            self._large_scene_lod_policy = SimpleNamespace(enabled=False)
            first_visual.build_scene_with_first_visual_staging(self, reset_camera=reset_camera)

        renderer = SimpleNamespace(ResetCamera=lambda: None)
        force_arrows_visible = False
        force_vectors = None
        dipole_arrow_visible = False
        dipole_vector = None
        _large_scene_lod_policy = SimpleNamespace(enabled=True)
        _build_atoms = lambda self: None
        _build_bonds = lambda self: None
        _build_crystal_cell = lambda self: None
        _build_crystal_overlays = lambda self: None
        _build_selection_highlights = lambda self: None
        _build_labels = lambda self: None
        refresh_mo_display = lambda self, render=False: None
        _sync_scene_layers = lambda self: None
        _focus_camera_on_molecule_center = lambda self: None
        _update_zoom_limits = lambda self: None
        _record_full_geometry_refresh_signature = lambda self: None
        _render = lambda self: None

    View().set_large_scene_full_quality(True)
    assert events.index("full_quality_requested") < events.index("full_quality_started")
    assert events.index("full_quality_started") < events.index("full_quality_ready")


def test_enrichment_discard_paths_emit_reason_and_manager_becomes_idle(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from PySide6 import QtCore
    import molecule_editor.gui.bond_order_enrichment as enrichment

    app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    events: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(enrichment, "startup_mark", lambda name, **metadata: events.append((name, metadata)))

    class Window:
        pass

    mol = _mol()
    window = Window()
    window.molecules = []
    manager = enrichment.BondOrderEnrichmentManager(window)
    manager._active[id(mol)] = object()  # type: ignore[assignment]
    manager._apply_result(
        enrichment.BondOrderEnrichmentResult(
            molecule_id=id(mol),
            revision=geometry_revision(mol),
            bond_count=1,
            orders=(2,),
            summary={"changed_count": 1},
            details=(),
            background_cpu_seconds=0.1,
        )
    )
    assert manager.is_idle is True
    discarded = [metadata for name, metadata in events if name == "background_enrichment_discarded"]
    assert discarded[-1]["reason"] == "document_closed"
    assert discarded[-1]["background_cpu_seconds"] == pytest.approx(0.1)
    del app


def test_run_child_profile_preserves_timeout_as_raw_result(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    profile = _load_module("tools/profile_startup.py", "profile_startup_timeout_1_2_26_test")

    def timeout(*args, **kwargs):
        raise __import__("subprocess").TimeoutExpired(args[0], 2.0, output="partial", stderr="blocked")

    monkeypatch.setattr(profile.subprocess, "run", timeout)
    request = profile.build_child_request(
        startup_paths=["large.xyz"],
        load_startup_files=True,
        wait_for_background_enrichment=True,
        request_full_quality=True,
        wait_for_full_quality=True,
        background_timeout_seconds=1.0,
    )
    result = profile.run_child_profile(request, timeout_seconds=2.0, offscreen=True, cwd=tmp_path)
    assert result["available"] is False
    assert result["timed_out"] is True
    assert result["error"]["type"] == "TimeoutExpired"
    assert result["requested_measurements"]["request_full_quality"] is True
    assert result["child_stdout_tail"] == ["partial"]


def test_enrichment_revision_change_and_worker_error_emit_discarded(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from PySide6 import QtCore
    from molecule_editor.core.geometry_stats import mark_molecule_geometry_changed
    import molecule_editor.gui.bond_order_enrichment as enrichment

    app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    events: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(enrichment, "startup_mark", lambda name, **metadata: events.append((name, metadata)))

    class Window:
        pass

    mol = _mol()
    window = Window()
    window.molecules = [mol]
    manager = enrichment.BondOrderEnrichmentManager(window)

    stale_revision = geometry_revision(mol)
    mark_molecule_geometry_changed(mol)
    manager._active[id(mol)] = object()  # type: ignore[assignment]
    manager._apply_result(
        enrichment.BondOrderEnrichmentResult(
            molecule_id=id(mol),
            revision=stale_revision,
            bond_count=1,
            orders=(2,),
            summary={},
            details=(),
            background_cpu_seconds=0.2,
        )
    )
    assert any(
        name == "background_enrichment_discarded" and metadata.get("reason") == "geometry_revision_changed"
        for name, metadata in events
    )

    mol.metadata[BOND_ORDER_INFERENCE_PENDING_KEY] = True
    manager._active[id(mol)] = object()  # type: ignore[assignment]
    manager._apply_result(
        enrichment.BondOrderEnrichmentResult(
            molecule_id=id(mol),
            revision=geometry_revision(mol),
            bond_count=1,
            orders=(),
            summary={},
            details=(),
            error="RuntimeError: failed",
            background_cpu_seconds=0.3,
        )
    )
    assert mol.metadata["bond_order_inference_background_error"] == "RuntimeError: failed"
    assert any(
        name == "background_enrichment_discarded" and metadata.get("reason") == "worker_error"
        for name, metadata in events
    )
    assert manager.is_idle is True
    del app
