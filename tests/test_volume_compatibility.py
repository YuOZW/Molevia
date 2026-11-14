import numpy as np

from molecule_editor.core.volume_analysis import compatibility_report, estimate_volume_memory, grids_compatible, values_as_3d, with_values_like
from molecule_editor.core.volumetric import VolumeGrid


def test_volume_compatibility_report_for_matching_grids():
    g1 = VolumeGrid((2, 2, 2), (0, 0, 0), ((1, 0, 0), (0, 1, 0), (0, 0, 1)), np.zeros(8))
    g2 = VolumeGrid((2, 2, 2), (0, 0, 0), ((1, 0, 0), (0, 1, 0), (0, 0, 1)), np.ones(8))
    report = compatibility_report(g1, g2)
    assert report.compatible
    assert grids_compatible(g1, g2)


def test_with_values_like_and_values_as_3d():
    g = VolumeGrid((2, 2, 2), (0, 0, 0), ((1, 0, 0), (0, 1, 0), (0, 0, 1)), np.zeros(8))
    updated = with_values_like(g, np.arange(8))
    assert updated.origin == g.origin
    assert values_as_3d(updated).shape == (2, 2, 2)
    assert values_as_3d(updated)[1, 1, 1] == 7


def test_estimate_volume_memory_message():
    estimate = estimate_volume_memory((3, 4, 5), arrays=3)
    assert estimate.voxels == 60
    assert "3x4x5" in estimate.message
