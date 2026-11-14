from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from molecule_editor.core.annotation_model import AnnotationLayer, new_atom_label, new_position_callout
from molecule_editor.core.diagnostics import DiagnosticBundle, DiagnosticMessage, diagnostic_from_exception
from molecule_editor.core.distribution import build_windows_distribution_plan, write_windows_launcher
from molecule_editor.core.help_topics import builtin_help_topics, help_topic_path, topic_for_error_code
from molecule_editor.core.performance_profiles import performance_case, performance_manifest
from molecule_editor.core.shortcut_registry import default_shortcuts, effective_shortcuts, find_shortcut_conflicts
from molecule_editor.rendering.quality import apply_rendering_quality_preset, builtin_rendering_quality_presets, restore_rendering_quality_state

ROOT = Path(__file__).resolve().parents[1]


class FakeRenderWindow:
    def __init__(self) -> None:
        self.multisamples = 2

    def GetMultiSamples(self) -> int:
        return self.multisamples

    def SetMultiSamples(self, value: int) -> None:
        self.multisamples = int(value)


class FakeRenderer:
    def __init__(self) -> None:
        self.fxaa = False
        self.depth_peeling = False
        self.peels = 0
        self.occlusion = 0.0
        self.shadows = False
        self.ssao = False

    def GetUseFXAA(self) -> bool:
        return self.fxaa

    def UseFXAAOn(self) -> None:
        self.fxaa = True

    def UseFXAAOff(self) -> None:
        self.fxaa = False

    def GetUseDepthPeeling(self) -> bool:
        return self.depth_peeling

    def UseDepthPeelingOn(self) -> None:
        self.depth_peeling = True

    def UseDepthPeelingOff(self) -> None:
        self.depth_peeling = False

    def GetMaximumNumberOfPeels(self) -> int:
        return self.peels

    def SetMaximumNumberOfPeels(self, value: int) -> None:
        self.peels = int(value)

    def GetOcclusionRatio(self) -> float:
        return self.occlusion

    def SetOcclusionRatio(self, value: float) -> None:
        self.occlusion = float(value)

    def GetUseShadows(self) -> bool:
        return self.shadows

    def UseShadowsOn(self) -> None:
        self.shadows = True

    def UseShadowsOff(self) -> None:
        self.shadows = False

    def GetUseSSAO(self) -> bool:
        return self.ssao

    def UseSSAOOn(self) -> None:
        self.ssao = True

    def UseSSAOOff(self) -> None:
        self.ssao = False


def test_windows_distribution_plan_is_dry_run_and_serializable() -> None:
    plan = build_windows_distribution_plan(ROOT, ROOT / "dist" / "windows", include_xtb_vendor=True, create_shortcuts=True)
    data = plan.to_dict()
    assert data["project_root"] == str(ROOT.resolve())
    assert any(step["name"] == "Build source release" for step in data["steps"])
    assert any("xTB" in warning for warning in data["warnings"])
    assert "tools/build_release.py" in plan.powershell_script()
    assert "main.py" in write_windows_launcher(ROOT)


def test_package_windows_cli_prints_json() -> None:
    result = subprocess.run(
        [sys.executable, "tools/package_windows.py", "--root", str(ROOT), "--out-dir", str(ROOT / "dist" / "windows-test")],
        cwd=str(ROOT),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    data = json.loads(result.stdout)
    assert data["steps"]


def test_rendering_quality_presets_apply_and_restore_on_fake_vtk() -> None:
    renderer = FakeRenderer()
    window = FakeRenderWindow()
    old = apply_rendering_quality_preset(renderer, window, "publication_export")
    assert window.multisamples == 16
    assert renderer.fxaa is True
    assert renderer.depth_peeling is True
    assert renderer.shadows is True
    restore_rendering_quality_state(renderer, window, old)
    assert window.multisamples == 2
    assert renderer.fxaa is False
    assert "transparent_surface" in builtin_rendering_quality_presets()


def test_annotation_layer_roundtrip() -> None:
    layer = AnnotationLayer().add(new_atom_label(0, "donor", annotation_id="a1")).add(new_position_callout((1.0, 2.0, 3.0), "callout", annotation_id="p1"))
    loaded = AnnotationLayer.from_dict(layer.to_dict())
    assert loaded == layer
    assert [item.annotation_id for item in loaded.visible_items()] == ["a1", "p1"]
    assert loaded.remove("a1").visible_items()[0].text == "callout"


def test_shortcut_conflict_detection() -> None:
    assert "file.open" in default_shortcuts()
    effective = effective_shortcuts({"file.open": "Ctrl+Alt+O"})
    assert effective["file.open"] == "Ctrl+Alt+O"
    conflicts = find_shortcut_conflicts({"file.open": "Ctrl+S"})
    assert "Ctrl+S" in conflicts
    assert set(conflicts["Ctrl+S"]) >= {"file.open", "file.save"}


def test_help_topics_and_error_mapping_exist() -> None:
    topics = builtin_help_topics()
    assert "cube_esp_surface" in topics
    assert help_topic_path("cube_esp_surface", ROOT / "docs").exists()
    assert topic_for_error_code("LAMMPS_DUMP_PARSE") == "lammps"
    assert topic_for_error_code("CUBE_GRID_MISMATCH") == "cube_esp_surface"


def test_diagnostic_copy_text_and_exception_mapping() -> None:
    try:
        raise RuntimeError("boom")
    except RuntimeError as exc:
        msg = diagnostic_from_exception(exc, error_code="remote_ssh_failed", context={"host": "example"})
    bundle = DiagnosticBundle("Failure", (msg, DiagnosticMessage("warning", "second", error_code="cube")))
    text = bundle.copy_text()
    assert "remote_ssh_failed" in text
    assert "host: example" in text
    assert bundle.worst_severity() == "error"


def test_performance_case_manifest_documents_heavy_sizes() -> None:
    case = performance_case("synthetic_xyz_load")
    assert case.active_size(heavy=False) == 2000
    assert case.active_size(heavy=True) == 10000
    assert any(item["case_id"] == "volume_grid_memory" for item in performance_manifest())
