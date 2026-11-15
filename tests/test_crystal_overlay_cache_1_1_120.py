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


class FakeOverlayView(CrystalOverlayMixin):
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
        self._init_crystal_overlay_cache()

    def _add_actor(self, actor, layer) -> None:  # noqa: ANN001
        self.added.append(actor)

    def _remove_actors(self, actors) -> None:  # noqa: ANN001
        self.removed.extend(list(actors or []))

    def request_dirty_refresh(self, flags: DirtyRefreshFlags, *, source: str = "dirty_refresh", **kwargs) -> bool:  # noqa: ANN003
        self.dirty_requests.append((flags, source))
        return True

    def _build_interaction_overlays(self) -> None:
        self.calls.append("interactions")
        self._add_overlay_actor(FakeActor("interactions"))

    def _build_thermal_ellipsoid_overlays(self) -> None:
        self.calls.append("ellipsoid")
        self._add_overlay_actor(FakeActor("ellipsoid"))

    def _build_miller_plane_overlay(self) -> None:
        self.calls.append("miller_plane")
        self._add_overlay_actor(FakeActor("miller_plane"))

    def _build_void_surface_overlay(self) -> None:
        self.calls.append("void")
        self._add_overlay_actor(FakeActor("void"))

    def _build_polyhedra_overlay(self) -> None:
        self.calls.append("polyhedra")
        self._add_overlay_actor(FakeActor("polyhedra"))

    def _build_bfdh_morphology_overlay(self) -> None:
        self.calls.append("morphology")
        self._add_overlay_actor(FakeActor("morphology"))


def test_static_crystal_overlay_setters_are_category_deferred_not_topology_refresh() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view_crystal_overlays.py").read_text(encoding="utf-8")

    assert "CRYSTAL_OVERLAY_CATEGORIES" in source
    assert "_request_crystal_overlay_category_refresh" in source
    assert 'self._request_crystal_overlay_category_refresh("ellipsoid", source="set_crystal_ellipsoid_visible")' in source
    assert 'source="set_crystal_ellipsoid_probability"' in source
    assert 'source="set_crystal_morphology_visible"' in source
    assert 'DirtyRefreshFlags(topology_dirty=True), source="set_crystal_ellipsoid_visible"' not in source
    assert 'DirtyRefreshFlags(topology_dirty=True), source="set_crystal_ellipsoid_probability"' not in source


def test_dirty_refresh_no_longer_drops_every_crystal_overlay_actor() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view_dirty_refresh.py").read_text(encoding="utf-8")

    assert "categories=\",\".join(sorted(categories))" in source
    assert "self._refresh_crystal_overlay_categories(categories or None)" in source
    assert 'self._remove_actors(getattr(self, "crystal_overlay_actors", []) or [])' in source
    assert "not hasattr(self, \"_refresh_crystal_overlay_categories\")" in source


def test_category_refresh_only_rebuilds_dirty_overlay_category_and_caches_actor() -> None:
    view = FakeOverlayView()
    view.crystal_morphology_visible = True

    view._mark_crystal_overlay_categories_dirty("morphology")
    view._refresh_crystal_overlay_categories(view._crystal_overlay_dirty_categories)

    assert view.calls == ["morphology"]
    first_actor = view._crystal_overlay_category_actors["morphology"][0]
    assert first_actor.name == "morphology"
    assert first_actor in view.crystal_overlay_actors

    view.calls.clear()
    view._mark_crystal_overlay_categories_dirty("morphology")
    view._refresh_crystal_overlay_categories(view._crystal_overlay_dirty_categories)

    assert view.calls == []
    assert view._crystal_overlay_category_actors["morphology"][0] is first_actor


def test_hidden_overlay_category_detaches_cached_actor_and_reuses_it_on_enable() -> None:
    view = FakeOverlayView()
    view.crystal_morphology_visible = True
    view._refresh_crystal_overlay_categories({"morphology"})
    actor = view._crystal_overlay_category_actors["morphology"][0]
    view.calls.clear()

    view.crystal_morphology_visible = False
    view._refresh_crystal_overlay_categories({"morphology"})

    assert view.calls == []
    assert actor in view.removed
    assert actor not in view.crystal_overlay_actors
    assert view._crystal_overlay_category_actors["morphology"] == []

    view.crystal_morphology_visible = True
    view._refresh_crystal_overlay_categories({"morphology"})

    assert view.calls == []
    assert actor in view.crystal_overlay_actors
    assert view._crystal_overlay_category_actors["morphology"] == [actor]


def test_overlay_setters_mark_only_their_category_when_timer_is_unavailable() -> None:
    view = FakeOverlayView()

    view.set_crystal_morphology_visible(True, max_index=4)

    assert view._crystal_overlay_dirty_categories == {"morphology"}
    assert view.dirty_requests[-1][0].crystal_dirty is True
    assert view.dirty_requests[-1][1] == "set_crystal_morphology_visible"


def test_empty_contact_and_miller_visibility_paths_avoid_full_scene_refresh() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "main_window_crystal_overlay_settings.py").read_text(encoding="utf-8")

    assert 'refresher("interactions", source="custom_contact_empty")' in source
    assert 'refresher("interactions", source="highlight_contact_empty")' in source
    assert 'refresher("miller_plane", source="miller_plane_visible")' in source
    assert 'refresh_scene(reset_camera=False)' not in source
