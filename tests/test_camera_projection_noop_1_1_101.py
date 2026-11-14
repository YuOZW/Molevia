from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_camera_projection_setter_has_noop_guard() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")

    assert "target_parallel = mode == \"Orthographic\"" in source
    assert "current_parallel = bool(camera.GetParallelProjection())" in source
    assert "self.camera_projection_mode == mode and current_parallel == target_parallel" in source
    assert 'perf_event("gui.molecule_view.set_camera_projection_mode_noop"' in source
    assert "return" in source
