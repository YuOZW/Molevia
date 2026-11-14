from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from molecule_editor.core.models import Atom, CubeData, Molecule
from molecule_editor.core.volumetric import VolumeGrid


def _cube(label: str = "cube", *, kind: str = "scalar") -> CubeData:
    grid = VolumeGrid(
        dimensions=(3, 3, 3),
        origin=(-1.0, -1.0, -1.0),
        axes=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        values=np.linspace(-1.0, 1.0, 27, dtype=np.float32),
    )
    return CubeData(path=f"{label}.cube", image=None, scalar_range=grid.scalar_range, kind=kind, label=label, grid=grid)


def test_1_1_86_cube_surface_registration_visibility_and_isovalue() -> None:
    from molecule_editor.core.surface_manager import SurfaceDisplaySettings, SurfaceManager

    manager = SurfaceManager()
    record = manager.register_cube_surface(_cube("homo", kind="molecular_orbital"), source_id="calc1")

    assert record.surface_id.startswith("surface-")
    assert record.label == "homo"
    assert record.settings.visible is True
    assert manager.cache.entries(kind="molecular_orbital")

    manager.set_visibility(record.surface_id, False)
    assert manager.get(record.surface_id).settings.visible is False
    assert manager.visible_surface_ids() == []

    manager.update_settings(record.surface_id, SurfaceDisplaySettings(isovalue=0.035, opacity=0.42, visible=True))
    updated = manager.get(record.surface_id)
    assert updated.settings.isovalue == pytest.approx(0.035)
    assert updated.settings.opacity == pytest.approx(0.42)

    plans = manager.render_plans(record.surface_id)
    assert [plan.lobe for plan in plans] == ["positive", "negative"]
    assert plans[0].isovalue == pytest.approx(0.035)
    assert plans[1].isovalue == pytest.approx(-0.035)


def test_1_1_86_multiple_surface_state_save_restore_and_export_plan(tmp_path: Path) -> None:
    from molecule_editor.core.surface_manager import SurfaceImageExportOptions, SurfaceManager

    manager = SurfaceManager()
    mo = manager.register_cube_surface(_cube("mo", kind="molecular_orbital"), source_id="calc1")
    density = manager.register_cube_surface(_cube("density", kind="electron_density"), source_id="calc1")
    manager.set_visibility(density.surface_id, False)
    manager.set_isovalue(mo.surface_id, 0.05)
    manager.set_opacity(mo.surface_id, 0.7)

    state = manager.to_state_dict()
    assert len(state["surfaces"]) == 2
    assert state["surfaces"][0]["settings"]["isovalue"] == pytest.approx(0.05)

    restored = SurfaceManager.from_state_dict(state, cube_lookup={"mo": _cube("mo", kind="molecular_orbital"), "density": _cube("density", kind="electron_density")})
    assert len(restored.surfaces()) == 2
    assert restored.get(mo.surface_id).settings.opacity == pytest.approx(0.7)
    assert restored.get(density.surface_id).settings.visible is False

    plan = restored.image_export_plan(SurfaceImageExportOptions(width=1600, height=1200, transparent_background=True))
    assert plan.width == 1600
    assert plan.transparent_background is True
    assert plan.visible_surface_ids == (mo.surface_id,)

    path = tmp_path / "surface_state.json"
    restored.save_state(path)
    loaded = SurfaceManager.load_state(path, cube_lookup={"mo": _cube("mo", kind="molecular_orbital"), "density": _cube("density", kind="electron_density")})
    assert loaded.get(mo.surface_id).settings.isovalue == pytest.approx(0.05)


def test_1_1_86_density_spin_esp_and_colormap_surface_modes() -> None:
    from molecule_editor.core.surface_manager import SurfaceManager

    manager = SurfaceManager()
    density = manager.register_cube_surface(_cube("rho", kind="electron_density"), source_id="calc1")
    spin = manager.register_cube_surface(_cube("spin", kind="spin_density"), source_id="calc1")
    esp = manager.register_esp_surface(_cube("esp", kind="esp"), source_id="calc1")

    assert manager.get(density.surface_id).settings.show_negative_lobe is False
    assert manager.get(spin.surface_id).settings.show_negative_lobe is True
    assert manager.get(esp.surface_id).source_type == "esp"

    manager.set_color_map(density.surface_id, color_map="esp", mapped_color_surface_id=esp.surface_id)
    record = manager.get(density.surface_id)
    assert record.settings.color_map == "esp"
    assert record.settings.mapped_color_surface_id == esp.surface_id


def test_1_1_86_register_fchk_orbital_and_density_surface_when_vtk_available() -> None:
    pytest.importorskip("vtkmodules", reason="FCHK preview image generation needs VTK")
    from molecule_editor.core.surface_manager import SurfaceManager

    mol = Molecule(
        name="water_fchk",
        path="water.fchk",
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.8, 0.0, 0.0), Atom("H", -0.2, 0.7, 0.0)],
        metadata={
            "orbital_analysis": {
                "orbitals": [
                    {"index": 1, "rank": "HOMO", "spin": "Restricted", "occupation": 2.0, "is_placeholder_drawable": True}
                ]
            }
        },
    )
    manager = SurfaceManager()
    orbital = manager.register_fchk_orbital_surface(mol, mol.metadata["orbital_analysis"]["orbitals"][0], grid_spacing=0.8, max_axis_points=16)
    density = manager.register_density_surface(mol, "electron_density", grid_spacing=0.8, max_axis_points=16)

    assert orbital.source_type == "fchk_orbital"
    assert orbital.cube.kind == "molecular_orbital"
    assert density.source_type == "electron_density"
    assert density.cube.kind == "electron_density"
