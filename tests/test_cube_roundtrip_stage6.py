from __future__ import annotations

import numpy as np

from molecule_editor.core.models import Atom, CubeData, Molecule
from molecule_editor.core.molecule_io import parse_cube, write_cube
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.rendering.volume import volume_grid_to_vtk_image, vtk_image_to_volume_grid


def test_volume_grid_vtk_roundtrip():
    values = np.arange(8, dtype=np.float32)
    grid = VolumeGrid(dimensions=(2, 2, 2), origin=(-1.0, -1.0, -1.0), axes=((0.5, 0, 0), (0, 0.5, 0), (0, 0, 0.5)), values=values)
    image = volume_grid_to_vtk_image(grid, scalar_name="test")
    restored = vtk_image_to_volume_grid(image)
    assert restored.dimensions == grid.dimensions
    assert restored.origin == grid.origin
    assert np.allclose(restored.values, values)


def test_write_cube_accepts_backend_neutral_grid(tmp_path):
    values = np.asarray([0.1, 0.2, -0.3, 0.4, 0.5, -0.6, 0.7, 0.8], dtype=np.float32)
    grid = VolumeGrid(dimensions=(2, 2, 2), origin=(0.0, 0.0, 0.0), axes=((0.4, 0, 0), (0, 0.4, 0), (0, 0, 0.4)), values=values)
    cube = CubeData(path="grid://test", image=None, scalar_range=grid.scalar_range, kind="scalar", label="grid", grid=grid)
    mol = Molecule(name="h", path="h.xyz", atoms=[Atom("H", 0.0, 0.0, 0.0)])
    out = tmp_path / "grid.cube"
    write_cube(str(out), mol, cube)
    parsed = parse_cube(str(out))
    assert parsed.grid is not None
    assert parsed.grid.dimensions == (2, 2, 2)
    assert np.allclose(parsed.grid.values, values, atol=1e-5)
