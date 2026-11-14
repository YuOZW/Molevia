from __future__ import annotations

from pathlib import Path

from molecule_editor.gui.molecule_view_crystal_overlays import CrystalOverlayMixin
from molecule_editor.rendering.dirty_refresh import DirtyRefreshFlags

ROOT = Path(__file__).resolve().parents[1]


class FakeActor:
    def __init__(self, name: str) -> None:
        self.name = name
        self.visible = True

    def SetVisibility(self, visible: bool) -> None:
        self.visible = bool(visible)


class FakeTimer:
    def __init__(self) -> None:
        self.started: list[int] = []
        self._active = False

    def start(self, interval: int = 0) -> None:
        self.started.append(int(interval))
        self._active = True

    def isActive(self) -> bool:
        return self._active

    def fire(self) -> None:
        self._active = False


class FakeSlicedOverlayView(CrystalOverlayMixin):
    def __init__(self) -> None:
        self.molecule = None
        self.color_mode = "Default"
        self.style_mode = "Default"
        self.selected_atoms = []
        self.crystal_overlay_actors: list[FakeActor] = []
        self.crystal_hbond_visible = False
        self.crystal_short_contact_visible = False
        self.crystal_halogen_visible = False
        self.crystal_pi_visible = False
        self.crystal_ch_pi_visible = False
        self.crystal_custom_contact_visible = False
        self.crystal_custom_contacts = []
        self.crystal_highlight_contact_visible = False
        self.crystal_highlight_contacts = []
        self.crystal_ellipsoid_visible = False
        self.crystal_ellipsoid_probability = 50
        self.crystal_ellipsoid_style = "solid"
        self.crystal_miller_plane = None
        self.crystal_void_visible = False
        self.crystal_void_probe_radius, self.crystal_void_grid = 1.2, 28
        self.crystal_void_threshold, self.crystal_void_surface_style = 0.0, "surface"
        self.crystal_polyhedra_enabled = False
        self.crystal_polyhedra_center_elements, self.crystal_polyhedra_ligand_elements = "*", "*"
        self.crystal_polyhedra_min_distance, self.crystal_polyhedra_max_distance = 1.4, 3.1
        self.crystal_morphology_visible, self.crystal_morphology_max_index = False, 3
        self._scene_radius = 10.0
        self.added: list[FakeActor] = []
        self.removed: list[FakeActor] = []
        self.calls: list[str] = []
        self.dirty_requests: list[tuple[DirtyRefreshFlags, str]] = []
        self.render_count = 0
        self.sync_count = 0
        self._init_crystal_overlay_cache()
        self._crystal_overlay_slice_timer = FakeTimer()

    def _add_actor(self, actor, layer) -> None:  # noqa: ANN001
        self.added.append(actor)

    def _remove_actors(self, actors) -> None:  # noqa: ANN001
        self.removed.extend(list(actors or []))

    def request_dirty_refresh(self, flags: DirtyRefreshFlags, *, source: str = "dirty_refresh", **kwargs) -> bool:  # noqa: ANN003
        self.dirty_requests.append((flags, source))
        return True

    def request_render(self) -> None:
        self.render_count += 1

    def _sync_scene_layers(self) -> None:
        self.sync_count += 1

    def _build_interaction_overlays(self) -> None:
        self.calls.append("interactions")
        self._add_overlay_actor(FakeActor("interactions"))

    def _build_thermal_ellipsoid_overlays(self) -> None:
        self.calls.append("ellipsoid")
        self._add_overlay_actor(FakeActor("ellipsoid"))

    def _build_bfdh_morphology_overlay(self) -> None:
        self.calls.append("morphology")
        self._add_overlay_actor(FakeActor("morphology"))


def test_static_crystal_overlay_uses_sliced_update_timer() -> None:
    overlay_source = (ROOT / "molecule_editor" / "gui" / "molecule_view_crystal_overlays.py").read_text(encoding="utf-8")
    view_source = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")

    assert "_start_crystal_overlay_sliced_refresh" in overlay_source
    assert "_process_next_crystal_overlay_slice" in overlay_source
    assert "gui.molecule_view.crystal_overlay_sliced_update" in overlay_source
    assert "crystal_overlay_category_cache_hit" in overlay_source
    assert "MOLEVIA_CRYSTAL_OVERLAY_SLICE_INTERVAL_MS" in overlay_source
    assert "self._crystal_overlay_slice_timer" in view_source
    assert "self._process_next_crystal_overlay_slice" in view_source


def test_sliced_refresh_processes_one_dirty_category_per_timer_tick() -> None:
    view = FakeSlicedOverlayView()
    view.crystal_ellipsoid_visible = True
    view.crystal_morphology_visible = True

    assert view._start_crystal_overlay_sliced_refresh({"ellipsoid", "morphology"}, source="test", render=True) is True
    assert view._crystal_overlay_slice_queue == ["ellipsoid", "morphology"]
    assert view._crystal_overlay_slice_timer.started == [0]

    view._crystal_overlay_slice_timer.fire()
    view._process_next_crystal_overlay_slice()

    assert view.calls == ["ellipsoid"]
    assert view._crystal_overlay_slice_queue == ["morphology"]
    assert view.render_count == 1
    assert view.sync_count == 1

    view._crystal_overlay_slice_timer.fire()
    view._process_next_crystal_overlay_slice()

    assert view.calls == ["ellipsoid", "morphology"]
    assert view._crystal_overlay_slice_queue == []
    assert view.render_count == 2
    assert view.sync_count == 2


def test_sliced_refresh_uses_existing_category_cache_without_rebuild() -> None:
    view = FakeSlicedOverlayView()
    view.crystal_morphology_visible = True

    view._refresh_crystal_overlay_categories({"morphology"})
    first_actor = view._crystal_overlay_category_actors["morphology"][0]
    view.calls.clear()

    view._start_crystal_overlay_sliced_refresh({"morphology"}, source="test", render=True)
    view._crystal_overlay_slice_timer.fire()
    view._process_next_crystal_overlay_slice()

    assert view.calls == []
    assert view._crystal_overlay_category_actors["morphology"][0] is first_actor
    assert first_actor.visible is True
