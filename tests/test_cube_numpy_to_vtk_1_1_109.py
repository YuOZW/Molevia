from __future__ import annotations

import numpy as np

from molecule_editor.core.cube_fast import cube_values_to_vtk_point_order


def test_cube_values_to_vtk_point_order_matches_previous_nested_loop_mapping() -> None:
    dims = (2, 3, 4)
    values = np.arange(24, dtype=np.float32)

    converted = cube_values_to_vtk_point_order(values, dims)

    expected = np.empty(24, dtype=np.float32)
    k = 0
    nx, ny, nz = dims
    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                point_id = ix + nx * (iy + ny * iz)
                expected[point_id] = values[k]
                k += 1
    assert np.array_equal(converted, expected)
    assert converted.flags.c_contiguous


def test_cube_values_to_vtk_point_order_rejects_mismatched_value_count() -> None:
    try:
        cube_values_to_vtk_point_order(np.arange(7, dtype=np.float32), (2, 2, 2))
    except ValueError as exc:
        assert "expected 8" in str(exc)
    else:
        raise AssertionError("expected ValueError")
