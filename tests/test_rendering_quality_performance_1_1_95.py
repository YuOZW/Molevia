from __future__ import annotations

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.performance_profiles import performance_case, performance_manifest
from molecule_editor.rendering.quality_performance import (
    build_image_export_quality_plan,
    build_label_readability_plan,
    build_rendering_quality_performance_plan,
    build_selection_highlight_plan,
    build_surface_rendering_optimization_plan,
    cache_memory_diagnostics,
    memory_diagnostics_for_molecule,
)
from molecule_editor.settings.cache_keys import DisplayGeometryCacheKey
from molecule_editor.settings.display_geometry_cache import DisplayGeometryCache


def _chain_molecule(n_atoms: int = 12) -> Molecule:
    atoms = [Atom("C", float(i), 0.0, 0.0) for i in range(n_atoms)]
    bonds = [Bond(i, i + 1, 1) for i in range(n_atoms - 1)]
    return Molecule("chain", "", atoms, bonds, metadata={"crystal_structure": object()})


def _cache_key(mode: str = "packing_1x1x1") -> DisplayGeometryCacheKey:
    return DisplayGeometryCacheKey(
        source_structure_id="source-1",
        structure_revision=0,
        crystal_display_mode=mode,
        packing_range=((0, 1), (0, 1), (0, 1)),
        raw_asu_symmetry=False,
        molecule_preserving_packing=True,
    )


def test_rendering_quality_plan_balances_aa_transparency_and_export_quality() -> None:
    plan = build_rendering_quality_performance_plan(
        atom_count=6000,
        bond_count=6200,
        transparent_surface_count=2,
        label_count=900,
        export_scale=5,
    )

    assert plan.lod_level in {"large", "huge"}
    assert plan.anti_aliasing.multisamples >= 8
    assert plan.anti_aliasing.fxaa is True
    assert plan.transparent_rendering.depth_peeling is True
    assert plan.selection_highlight.radius_factor > 1.0
    assert plan.label_readability.outline_width_px >= 2
    assert plan.image_export.scale == 5
    assert "transparent" in plan.summary().lower()


def test_display_geometry_cache_memory_diagnostics_reports_pressure_and_entries() -> None:
    cache = DisplayGeometryCache(max_entries=8, max_entries_per_source=8, max_estimated_bytes=128 * 1024)
    mol = _chain_molecule(40)
    cache.put(_cache_key("packing_1x1x1"), mol)
    cache.put(_cache_key("packing_2x2x2"), mol)
    assert cache.get(_cache_key("packing_1x1x1")) is not None
    assert cache.get(_cache_key("packing_missing")) is None

    diagnostics = cache_memory_diagnostics(cache)

    assert diagnostics.entry_count >= 1
    assert diagnostics.estimated_bytes > 0
    assert diagnostics.memory_pressure in {"normal", "watch", "high", "critical"}
    assert diagnostics.hit_rate > 0.0
    assert diagnostics.entry_summaries
    assert "DisplayGeometry" in diagnostics.to_text()


def test_selection_label_surface_and_export_helpers_are_deterministic() -> None:
    selection = build_selection_highlight_plan(selected_count=25, atom_count=5000)
    label = build_label_readability_plan(background_rgb=(0.02, 0.02, 0.02), label_count=1200)
    surface = build_surface_rendering_optimization_plan(surface_count=3, total_grid_points=180**3, transparent=True)
    export = build_image_export_quality_plan(scale=9, transparent_background=True, width=5000, height=4000)

    assert selection.glyph_resolution <= 24
    assert label.text_color == "white"
    assert label.enable_depth_offset is True
    assert surface.decimation_target_reduction > 0.0
    assert surface.depth_peeling_required is True
    assert export.scale <= 8
    assert export.estimated_pixels == export.width * export.height * export.scale * export.scale


def test_large_rendering_benchmark_cases_are_registered() -> None:
    cases = {item["case_id"] for item in performance_manifest()}

    assert "large_crystal_packing_render" in cases
    assert "large_trajectory_playback" in cases
    assert performance_case("large_crystal_packing_render").active_size(heavy=False) >= 1000
    assert performance_case("large_trajectory_playback").metric == "frames_rendered"


def test_molecule_memory_diagnostics_flags_large_selection_state_without_cache_key_pollution() -> None:
    mol = _chain_molecule(100)
    before = _cache_key("packing_1x1x1")
    mol.metadata["selection_highlight_quality"] = {"outline_px": 3, "radius_factor": 1.25}
    mol.metadata["label_readability"] = {"outline_px": 2}
    after = _cache_key("packing_1x1x1")

    diagnostics = memory_diagnostics_for_molecule(mol, selected_atoms=range(70), label_count=90)

    assert diagnostics.atom_count == 100
    assert diagnostics.selection_count == 70
    assert diagnostics.estimated_bytes > 0
    assert before == after
