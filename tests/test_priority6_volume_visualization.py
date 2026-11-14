from __future__ import annotations

import math

import numpy as np

from molecule_editor.core.cube_math import CubeMathOperationPlan, execute_cube_math_plan
from molecule_editor.core.gto_conventions import compare_volume_to_reference, report_fchk_shell_conventions
from molecule_editor.core.models import Atom, CubeData, Molecule
from molecule_editor.core.slice_plane import clipping_mask, contour_slice, slice_volume
from molecule_editor.core.volume_cache import VolumeCache, orbital_shortcuts_from_analysis
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.rendering.surface_colormap import (
    SurfaceColorMapSettings,
    SurfaceColorRange,
    build_vertex_color_plan,
    sample_axis_aligned_grid,
)


def grid(values=None, dims=(3, 3, 3)) -> VolumeGrid:
    if values is None:
        xs, ys, zs = np.meshgrid(np.arange(dims[0]), np.arange(dims[1]), np.arange(dims[2]), indexing="ij")
        values = xs + ys + zs
    return VolumeGrid(dims, (0.0, 0.0, 0.0), ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)), np.asarray(values, dtype=np.float32).reshape(-1), "angstrom")


def cube(label: str, values=None) -> CubeData:
    g = grid(values)
    return CubeData(path="", image=None, scalar_range=g.scalar_range, kind="scalar", label=label, grid=g)


def test_volume_cache_and_orbital_shortcuts() -> None:
    mol = Molecule("water", "", [Atom("O", 0, 0, 0)])
    cache = VolumeCache()
    entry = cache.put_cube(cube("rho"), source_id="water", kind="electron_density", label="rho")
    assert len(cache) == 1
    assert entry.dimensions == (3, 3, 3)
    assert "voxels" in entry.memory_message

    analysis = {
        "orbitals": [
            {"spin": "Alpha", "spin_label": "α", "index": 4, "rank": "α-HOMO", "energy_ev": -5.0},
            {"spin": "Alpha", "spin_label": "α", "index": 5, "rank": "α-LUMO", "energy_ev": 1.0},
            {"spin": "Alpha", "spin_label": "α", "index": 8, "rank": "α-LUMO+3", "energy_ev": 9.0},
        ]
    }
    shortcuts = orbital_shortcuts_from_analysis(analysis, window=2)
    assert [s.index for s in shortcuts] == [4, 5]


def test_cube_math_operation_plan_density_and_spin_difference() -> None:
    a = cube("a", np.ones((3, 3, 3), dtype=np.float32) * 3.0)
    b = cube("b", np.ones((3, 3, 3), dtype=np.float32))
    diff = execute_cube_math_plan(CubeMathOperationPlan("density_difference"), a, b)
    assert diff.operation == "density_difference"
    assert diff.scalar_range == (2.0, 2.0)
    spin = execute_cube_math_plan(CubeMathOperationPlan("spin_density_difference"), a, b)
    assert spin.operation == "spin_density_difference"
    clipped = execute_cube_math_plan(CubeMathOperationPlan("clip", clip_min=0.0, clip_max=1.5), a)
    assert clipped.scalar_range == (1.5, 1.5)


def test_gto_convention_report_and_grid_reference_comparison() -> None:
    report = report_fchk_shell_conventions({"Shell types": [0, 1, -2, 3, 99]})
    assert report.unsupported_shell_types == (99,)
    assert report.has_warnings

    ref = grid()
    cmp_same = compare_volume_to_reference(ref, grid())
    assert cmp_same.compatible
    assert cmp_same.rms == 0.0
    assert math.isclose(cmp_same.correlation, 1.0)


def test_surface_colormap_sampling_and_vertex_plan() -> None:
    g = grid()
    assert math.isclose(sample_axis_aligned_grid(g, (0.5, 0.5, 0.5)), 1.5)
    settings = SurfaceColorMapSettings(SurfaceColorRange(-3.0, 3.0))
    plan = build_vertex_color_plan(np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]), g, settings)
    assert len(plan.records) == 2
    assert plan.scalar_range == (0.0, 3.0)
    assert len(plan.records[0].rgba) == 4


def test_slice_contour_and_clipping_mask() -> None:
    g = grid()
    sl = slice_volume(g, axis="z", index=1)
    assert sl.values.shape == (3, 3)
    contours = contour_slice(sl, [2.0])
    assert contours.levels == (2.0,)
    assert len(contours.polylines) == 1
    clipped = clipping_mask(g, axis="z", coordinate=1.0, keep="below")
    arr = np.asarray(clipped.values).reshape(clipped.dimensions)
    assert np.all(arr[:, :, 2] == 0.0)
