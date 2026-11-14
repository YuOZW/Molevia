import numpy as np

from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.rendering.surface_colormap import SurfaceColorMapPlan, SurfaceColorMapSettings, SurfaceColorRange, map_scalar_to_rgba, scalar_values_to_rgba


def grid(values):
    return VolumeGrid((2, 2, 2), (0, 0, 0), ((1, 0, 0), (0, 1, 0), (0, 0, 1)), np.asarray(values, dtype=np.float32))


def test_surface_colormap_maps_negative_and_positive_values():
    settings = SurfaceColorMapSettings(SurfaceColorRange(-1.0, 1.0))
    neg = map_scalar_to_rgba(-1.0, settings)
    pos = map_scalar_to_rgba(1.0, settings)
    assert neg != pos
    assert neg[3] == 1.0


def test_surface_colormap_plan_uses_compatible_grids():
    surface = grid(np.ones(8))
    color = grid(np.linspace(-1, 1, 8))
    plan = SurfaceColorMapPlan.build(surface, color)
    assert plan.color_for_flat_index(0) != plan.color_for_flat_index(7)
    rgba = scalar_values_to_rgba(color.values, plan.settings)
    assert rgba.shape == (8, 4)


def test_symmetric_range_from_grid_ignores_zero_range():
    rng = SurfaceColorRange.symmetric_from_grid(grid(np.zeros(8)))
    assert rng.vmin == -1.0
    assert rng.vmax == 1.0
