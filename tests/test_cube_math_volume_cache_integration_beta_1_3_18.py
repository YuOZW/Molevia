from __future__ import annotations

from pathlib import Path

import numpy as np

from molecule_editor.core.cube_math import CubeMathOperationPlan
from molecule_editor.core.cube_math_workflow import execute_cube_math_entries, register_cube_math_result
from molecule_editor.core.models import CubeData
from molecule_editor.core.volume_cache import VolumeCache
from molecule_editor.core.volumetric import VolumeGrid

ROOT = Path(__file__).resolve().parents[1]


def _cube(label: str, values, *, origin=(0.0, 0.0, 0.0)) -> CubeData:
    grid = VolumeGrid(
        dimensions=(2, 2, 2),
        origin=origin,
        axes=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        values=np.asarray(values, dtype=np.float32),
    )
    return CubeData(path=f"{label}.cube", image=None, scalar_range=grid.scalar_range, kind="scalar", label=label, grid=grid)


def test_incompatible_binary_operation_requires_explicit_resampling() -> None:
    cache = VolumeCache()
    left = cache.put_cube(_cube("A", np.arange(8)), source_id="left")
    right = cache.put_cube(_cube("B", np.arange(8), origin=(0.5, 0.0, 0.0)), source_id="right")

    from molecule_editor.core.volume_analysis import VolumeCompatibilityError
    import pytest

    with pytest.raises(VolumeCompatibilityError):
        execute_cube_math_entries(CubeMathOperationPlan("add", resample=False), left, right)

    prepared = execute_cube_math_entries(CubeMathOperationPlan("add", resample=True), left, right)
    assert prepared.provenance.resampled is True
    assert prepared.cube.grid.origin == left.cube.grid.origin
    assert prepared.cube.grid.axes == left.cube.grid.axes


def test_register_cube_math_result_keeps_provenance_in_cache_note_tags_and_cube_metadata() -> None:
    cache = VolumeCache()
    left = cache.put_cube(_cube("rhoA", np.ones(8) * 3.0), source_id="job-A", kind="electron_density")
    right = cache.put_cube(_cube("rhoB", np.ones(8)), source_id="job-B", kind="electron_density")
    prepared = execute_cube_math_entries(
        CubeMathOperationPlan("density_difference", left_label="rhoA", right_label="rhoB"),
        left,
        right,
        result_label="電子密度差 A-B",
    )

    result_cache = VolumeCache()
    entry = register_cube_math_result(result_cache, prepared)
    assert len(result_cache) == 1
    assert entry.cube is prepared.cube
    assert entry.key.kind == "cube_math"
    assert entry.key.label == "電子密度差 A-B"
    assert "input_a=" + left.key.as_text() in entry.note
    assert "input_b=" + right.key.as_text() in entry.note
    assert "operation=density_difference" in entry.note
    assert "cube-math" in entry.tags
    assert "operation:density_difference" in entry.tags
    assert prepared.cube.render_options["cube_math"]["input_a_key"] == left.key.as_text()


def test_main_window_cube_math_controller_owns_cache_display_and_save_integration() -> None:
    text = (ROOT / "molecule_editor" / "gui" / "main_window_cube_math.py").read_text(encoding="utf-8")
    assert "register_cube_math_result" in text
    assert "self.view.attach_cube" in text
    assert "write_cube" in text
    assert "get_save_file_name" in text
    assert "QFileDialog.getSaveFileName" not in text
    assert "resultAddRequested.connect" in text
    assert "resultDisplayRequested.connect" in text
    assert "resultSaveRequested.connect" in text
    main_text = (ROOT / "molecule_editor" / "gui" / "main_window.py").read_text(encoding="utf-8")
    assert "MainWindowCubeMathMixin" in main_text
