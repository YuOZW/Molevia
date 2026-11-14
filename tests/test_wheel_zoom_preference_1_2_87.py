from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_main_window_applies_wheel_zoom_to_lazy_view_host_at_startup() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "main_window.py").read_text(encoding="utf-8")
    lazy_host = (ROOT / "molecule_editor" / "gui" / "lazy_molecule_view.py").read_text(encoding="utf-8")
    assert "self.view.set_rotation_sensitivity(self.preferences.visual.rotation_sensitivity)" in source
    assert "self.view.set_wheel_zoom_factor(self.preferences.visual.wheel_zoom_factor)" in source
    assert "def set_wheel_zoom_factor(self, value: float)" in lazy_host
    assert 'object.__setattr__(self, "_wheel_zoom_factor"' in lazy_host
