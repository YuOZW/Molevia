from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_crystal_overlay_actor_builders_are_split_from_view_mixin() -> None:
    overlay_source = (ROOT / "molecule_editor" / "gui" / "molecule_view_crystal_overlays.py").read_text(encoding="utf-8")
    builders_source = (ROOT / "molecule_editor" / "rendering" / "crystal_overlay_actors.py").read_text(encoding="utf-8")

    assert "build_thermal_ellipsoid_actor" in overlay_source
    assert "build_miller_plane_actor" in overlay_source
    assert "build_crystal_cell_actor" in overlay_source
    assert "vtkAppendPolyData" not in overlay_source
    assert "def build_thermal_ellipsoid_actor" in builders_source
    assert "def build_miller_plane_actor" in builders_source
    assert "def build_crystal_cell_actor" in builders_source


def test_overlay_actors_use_actor_registry_layers() -> None:
    overlay_source = (ROOT / "molecule_editor" / "gui" / "molecule_view_crystal_overlays.py").read_text(encoding="utf-8")

    assert "self.renderer.AddActor(actor)" not in overlay_source
    assert "self._add_actor(actor, SceneLayer.INTERACTION)" in overlay_source
    assert "self._add_actor(actor, SceneLayer.CRYSTAL_CELL)" in overlay_source


def test_interactive_lod_actor_builder_is_split_from_view() -> None:
    view_source = (ROOT / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")
    lod_actor_source = (ROOT / "molecule_editor" / "rendering" / "lod_actors.py").read_text(encoding="utf-8")

    assert "from molecule_editor.rendering.lod_actors import build_interactive_bond_lod_actor" in view_source
    assert "bond_tube_sides_override=interactive_bond_tube_sides_for_counts" not in view_source
    assert "def build_interactive_bond_lod_actor" in lod_actor_source
    assert "bond_tube_sides_override=interactive_bond_tube_sides_for_counts" in lod_actor_source
