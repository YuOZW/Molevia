from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from molecule_editor.core.models import CubeData
from molecule_editor.core.surface_map_workflow import SurfaceMapWorkflow
from molecule_editor.core.volume_cache import VolumeCache
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.gui.main_window_surface_map import MainWindowSurfaceMapMixin
from molecule_editor.core.models import Molecule


def _cube(label: str, kind: str, *, origin=(0.0, 0.0, 0.0)) -> CubeData:
    values = np.linspace(-1.0, 1.0, 27, dtype=np.float32)
    if kind in {"electron_density", "density"}:
        values = np.abs(values) * 0.004
    grid = VolumeGrid(
        (3, 3, 3),
        origin,
        ((0.5, 0.0, 0.0), (0.0, 0.5, 0.0), (0.0, 0.0, 0.5)),
        values,
    )
    return CubeData("", None, grid.scalar_range, kind=kind, label=label, grid=grid)


def test_surface_workflow_uses_density_recommended_isovalue_and_lobe_controls() -> None:
    cache = VolumeCache()
    density = cache.put_cube(_cube("rho", "electron_density"), source_id="calc", label="rho")
    orbital = cache.put_cube(_cube("mo", "molecular_orbital"), source_id="calc", label="mo")
    workflow = SurfaceMapWorkflow(cache)

    density_request = workflow.prepare_surface_request(density, isovalue=None, opacity=0.7, show_positive=True, show_negative=False)
    assert density_request.isovalue == pytest.approx(0.001)
    assert density_request.show_positive is True
    assert density_request.show_negative is False

    orbital_request = workflow.prepare_surface_request(orbital, isovalue=0.025, opacity=0.5, show_positive=False, show_negative=True)
    assert orbital_request.isovalue == pytest.approx(0.025)
    assert orbital_request.show_positive is False
    assert orbital_request.show_negative is True


def test_mapped_surface_request_has_auto_symmetric_99_percent_range_and_explicit_resample() -> None:
    cache = VolumeCache()
    density = cache.put_cube(_cube("rho", "electron_density"), source_id="calc", label="rho")
    esp = cache.put_cube(_cube("esp", "esp", origin=(0.25, 0.0, 0.0)), source_id="calc", label="esp")
    workflow = SurfaceMapWorkflow(cache)

    with pytest.raises(Exception):
        workflow.prepare_mapped_surface_request(density, esp, isovalue=None, opacity=0.8, resample=False)

    request = workflow.prepare_mapped_surface_request(density, esp, isovalue=None, opacity=0.8, resample=True)
    assert request.isovalue == pytest.approx(0.001)
    assert request.resampled is True
    assert request.color_range.vmin == pytest.approx(-request.color_range.vmax)
    assert request.color_range.vmax > 0.0


def test_surface_map_dialog_is_no_longer_placeholder_and_exposes_required_controls() -> None:
    source = Path("molecule_editor/gui/surface_map_dialog.py").read_text(encoding="utf-8")
    assert "placeholder" not in source.lower()
    for token in (
        "surface_source_combo",
        "color_source_combo",
        "esp_charge_source_combo",
        "esp_quality_combo",
        "isovalue_spin",
        "opacity_spin",
        "positive_box",
        "negative_box",
        "auto_color_range_box",
        "resample_box",
        "preview_button",
        "apply_button",
        "add_esp_button",
    ):
        assert token in source
    assert "surfaceDisplayRequested" in source
    assert "mappedSurfaceDisplayRequested" in source
    assert "espAddRequested" in source


def test_main_window_surface_map_controller_connects_cache_render_and_esp_paths() -> None:
    controller = Path("molecule_editor/gui/main_window_surface_map.py").read_text(encoding="utf-8")
    main_window = Path("molecule_editor/gui/main_window.py").read_text(encoding="utf-8")
    assert "MainWindowSurfaceMapMixin" in main_window
    assert "surfaceDisplayRequested.connect" in controller
    assert "mappedSurfaceDisplayRequested.connect" in controller
    assert "espAddRequested.connect" in controller
    assert "display_surface_request" in controller
    assert "display_mapped_surface_request" in controller
    assert "register_esp_volume" in controller


def test_surface_map_requests_are_ignored_after_switching_documents() -> None:
    class StatusBar:
        def __init__(self) -> None:
            self.messages = []

        def showMessage(self, message: str, timeout: int = 0) -> None:
            self.messages.append((message, timeout))

    class View:
        def __init__(self) -> None:
            self.molecule = Molecule(name="other document", path="other.log", atoms=[])

        def ensure_view(self):
            raise AssertionError("stale surface requests must not mutate the active viewport")

    class Window:
        def __init__(self) -> None:
            self.view = View()
            self._status = StatusBar()

        def statusBar(self):
            return self._status

        def _surface_request_matches_current_document(self, entry):
            return MainWindowSurfaceMapMixin._surface_request_matches_current_document(self, entry)

    cache = VolumeCache()
    surface = cache.put_cube(_cube("mo", "molecular_orbital"), source_id="source.fchk", label="mo")
    color = cache.put_cube(_cube("rho", "electron_density"), source_id="source.fchk", label="rho")
    workflow = SurfaceMapWorkflow(cache)
    surface_request = workflow.prepare_surface_request(
        surface, isovalue=0.05, opacity=0.6, show_positive=True, show_negative=False,
    )
    mapped_request = workflow.prepare_mapped_surface_request(
        surface, color, isovalue=0.05, opacity=0.6, show_positive=True, show_negative=False,
    )
    window = Window()

    MainWindowSurfaceMapMixin._display_surface_map_surface(window, surface_request)
    MainWindowSurfaceMapMixin._display_surface_map_mapped(window, mapped_request)

    assert len(window._status.messages) == 2
    assert all("対象文書が切り替わっています" in message for message, _timeout in window._status.messages)
