from __future__ import annotations

import numpy as np

from molecule_editor.core.models import Atom, CubeData, Molecule
from molecule_editor.core.volumetric import VolumeGrid


def _cube() -> CubeData:
    grid = VolumeGrid(
        dimensions=(2, 2, 2),
        origin=(0.0, 0.0, 0.0),
        axes=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        values=np.linspace(-1.0, 1.0, 8, dtype=np.float32),
    )
    return CubeData(path="generated", image=None, scalar_range=grid.scalar_range, kind="molecular_orbital", label="HOMO", grid=grid)


def test_surface_manager_looks_up_mo_cache_before_generator(monkeypatch) -> None:
    from molecule_editor.core import fchk
    from molecule_editor.core.surface_manager import SurfaceManager

    calls = []

    def fake_generate(mol, orbital, **options):
        calls.append((id(mol), orbital["index"], dict(options)))
        return _cube()

    monkeypatch.setattr(fchk, "make_fchk_orbital_preview_cube", fake_generate)
    mol = Molecule(name="x", path="", atoms=[Atom("H", 0.0, 0.0, 0.0)])
    orbital = {"index": 1, "spin": "Restricted", "rank": "HOMO"}
    manager = SurfaceManager()

    first = manager.register_fchk_orbital_surface(mol, orbital, grid_spacing=0.5, max_axis_points=24)
    second = manager.register_fchk_orbital_surface(mol, orbital, grid_spacing=0.5, max_axis_points=24)

    assert first.cube is second.cube
    assert len(calls) == 1
