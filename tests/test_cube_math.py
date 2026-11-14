import numpy as np
import pytest

from molecule_editor.core.cube_math import add_grids, clip_grid, density_difference, normalize_grid, scale_grid, subtract_grids
from molecule_editor.core.volume_analysis import VolumeCompatibilityError, assert_compatible_grids, resample_to_grid
from molecule_editor.core.volumetric import VolumeGrid


def grid(values, *, origin=(0.0, 0.0, 0.0), spacing=1.0):
    return VolumeGrid(
        dimensions=(2, 2, 2),
        origin=origin,
        axes=((spacing, 0.0, 0.0), (0.0, spacing, 0.0), (0.0, 0.0, spacing)),
        values=np.asarray(values, dtype=np.float32),
    )


def test_cube_add_subtract_and_density_difference():
    a = grid(np.arange(8, dtype=np.float32))
    b = grid(np.ones(8, dtype=np.float32) * 2)

    assert np.allclose(add_grids(a, b).grid.values, np.arange(8) + 2)
    assert np.allclose(subtract_grids(a, b).grid.values, np.arange(8) - 2)
    assert density_difference(a, b).operation == "density_difference"


def test_cube_scale_normalize_and_clip():
    g = grid([-2, -1, 0, 1, 2, 3, 4, 5])

    assert np.allclose(scale_grid(g, 0.5).grid.values, np.asarray(g.values) * 0.5)
    assert np.isclose(np.max(np.abs(normalize_grid(g, target_abs=2.0).grid.values)), 2.0)
    assert clip_grid(g, -1.0, 2.0).grid.scalar_range == (-1.0, 2.0)


def test_incompatible_cube_grids_raise_without_resampling():
    a = grid(np.arange(8))
    b = grid(np.arange(8), origin=(0.5, 0.0, 0.0))
    with pytest.raises(VolumeCompatibilityError):
        assert_compatible_grids(a, b)
    with pytest.raises(VolumeCompatibilityError):
        add_grids(a, b)


def test_resample_to_grid_nearest_preserves_target_geometry():
    source = grid(np.arange(8), spacing=1.0)
    target = grid(np.zeros(8), spacing=0.5)
    out = resample_to_grid(source, target, method="nearest")
    assert out.dimensions == target.dimensions
    assert out.axes == target.axes
    assert out.values[0] == source.values[0]
