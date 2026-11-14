import pytest

pytest.importorskip("PySide6")

from molecule_editor.core.models import Atom, CubeData, Molecule
from molecule_editor.core.orbital_grid import GridSpec
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.gui.surface_map_dialog import SurfaceMapDialogModel


def test_surface_map_dialog_model_makes_esp_cube_preview():
    mol = Molecule("hcl", "", [Atom("H", -0.5, 0, 0, charge=1.0), Atom("Cl", 0.5, 0, 0, charge=-1.0)])
    model = SurfaceMapDialogModel()
    preview = model.make_esp_preview(mol, spec=GridSpec(spacing=0.6, padding=0.4, max_axis_points=6))
    assert preview.cube is not None
    assert preview.cube.kind == "esp"
    assert "ESP" in preview.title


def test_surface_map_dialog_model_makes_colormap_plan():
    grid = VolumeGrid((2, 2, 2), (0, 0, 0), ((1, 0, 0), (0, 1, 0), (0, 0, 1)), list(range(8)))
    surface = CubeData("", None, grid.scalar_range, kind="density", label="density", grid=grid)
    color = CubeData("", None, grid.scalar_range, kind="esp", label="esp", grid=grid)
    preview = SurfaceMapDialogModel().make_colormap_plan(surface, color)
    assert preview.plan is not None
    assert preview.plan.color_for_flat_index(0) != preview.plan.color_for_flat_index(7)
