import pytest

pytestmark = pytest.mark.performance

from molecule_editor.core.volume_analysis import estimate_volume_memory


def test_volume_grid_memory_estimate_smoke() -> None:
    estimate = estimate_volume_memory((40, 30, 20), arrays=3)
    assert estimate.voxels == 24_000
    assert estimate.working_bytes == 24_000 * 4 * 3
    assert "40x30x20" in estimate.message
