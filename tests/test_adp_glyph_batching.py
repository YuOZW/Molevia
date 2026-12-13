import numpy as np
import pytest

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.crystal.adp import probability_scale
from molecule_editor.rendering.crystal_overlay_actors import build_thermal_ellipsoid_actor, build_thermal_ellipsoid_outline_actor


def large_adp_molecule(count=2501):
    angle = np.deg2rad(37.0)
    rotation = np.array([[np.cos(angle), -np.sin(angle), 0], [np.sin(angle), np.cos(angle), 0], [0, 0, 1]])
    tensor = rotation @ np.diag([0.01, 0.09, 0.25]) @ rotation.T
    molecule = Molecule("glyphs", "", [Atom("C", 0, 0, 0) for _ in range(count)], [], metadata={
        "crystal_view": True,
        "crystal_instances": [{"site_index": index, "uij": tensor.tolist(), "uij_basis": "cartesian"} for index in range(count)],
        "figure_source_indices": tuple(range(100, 100 + count)),
    })
    return molecule, tensor


def test_large_glyphs_preserve_full_adp_orientation_scale_status_and_ids():
    import vtk
    from vtkmodules.util.numpy_support import vtk_to_numpy

    molecule, tensor = large_adp_molecule()
    molecule.metadata["crystal_instances"][-1] = {"uij": np.diag([0.01, -0.02, 0.03]).tolist()}
    actor = build_thermal_ellipsoid_actor(molecule, color_mode="Default", style_mode="solid", probability=43)
    mapper = actor.GetMapper()
    assert mapper.IsA("vtkGlyph3DMapper") and actor.adp_glyph_batched
    mapper.Update()
    data = mapper.GetInput()
    assert data.GetNumberOfPoints() == len(molecule.atoms)
    assert data.GetNumberOfPolys() == 0
    point_data = data.GetPointData()
    scales = vtk_to_numpy(point_data.GetArray("adp_scale"))
    quaternion = vtk_to_numpy(point_data.GetArray("adp_orientation"))[0]
    rotation = [[0.0] * 3 for _ in range(3)]
    vtk.vtkMath.QuaternionToMatrix3x3(quaternion, rotation)
    transform = np.asarray(rotation) @ np.diag(scales[0])
    np.testing.assert_allclose(transform @ transform.T, tensor * probability_scale(0.43) ** 2, atol=1e-12)
    assert actor.adp_display_status[-1] == "invalid"
    assert vtk_to_numpy(point_data.GetScalars())[-1].tolist() == [230, 55, 160]
    assert vtk_to_numpy(point_data.GetArray("source_atom_index")).tolist() == list(range(100, 100 + len(molecule.atoms)))
    assert build_thermal_ellipsoid_outline_actor(actor, vtk.vtkCamera()) is None
    assert "without silhouette outlines" in molecule.metadata["crystal_ellipsoid_outline_status"]


def test_publication_freeze_deep_copies_quaternion_scale_and_source():
    from molecule_editor.gui.crystal_figure_png import _freeze_prop
    from vtkmodules.util.numpy_support import vtk_to_numpy

    molecule, _ = large_adp_molecule()
    actor = build_thermal_ellipsoid_actor(molecule, color_mode="Default", style_mode="translucent", probability=43)
    frozen = _freeze_prop(actor)
    mapper, frozen_mapper = actor.GetMapper(), frozen.GetMapper()
    assert mapper.GetScaleMode() == frozen_mapper.GetScaleMode()
    assert mapper.GetOrientationMode() == frozen_mapper.GetOrientationMode()
    assert mapper.GetOrient() == frozen_mapper.GetOrient()
    assert frozen.GetProperty().GetOpacity() == pytest.approx(0.38)
    for name in ("adp_scale", "adp_orientation", "colors", "source_atom_index"):
        source_array = mapper.GetInput().GetPointData().GetArray(name)
        frozen_array = frozen_mapper.GetInput().GetPointData().GetArray(name)
        np.testing.assert_array_equal(vtk_to_numpy(source_array), vtk_to_numpy(frozen_array))
        original = frozen_array.GetTuple(0)
        source_array.SetComponent(0, 0, 0)
        assert frozen_array.GetTuple(0) == original
    assert frozen_mapper.GetSource(0) is not mapper.GetSource(0)


@pytest.mark.filterwarnings("error::DeprecationWarning")
def test_small_and_ortep_scenes_keep_polygonal_mapper():
    from vtkmodules.util.numpy_support import vtk_to_numpy

    molecule, tensor = large_adp_molecule(2)
    inverse = np.linalg.inv(tensor)
    for style in ("solid", "translucent", "ortep", "wireframe"):
        actor = build_thermal_ellipsoid_actor(molecule, color_mode="Default", style_mode=style, probability=43)
        mapper = actor.GetMapper()
        assert mapper.IsA("vtkPolyDataMapper")
        assert not actor.adp_glyph_batched
        mapper.Update()
        mesh = mapper.GetInput()
        assert mesh.GetNumberOfPolys() > 0
        points = vtk_to_numpy(mesh.GetPoints().GetData())
        # Both atoms are centered at the origin. The sphere source stores
        # single-precision vertices on the rotated probability ellipsoid.
        radius_squared = np.einsum("ij,jk,ik->i", points, inverse, points)
        np.testing.assert_allclose(radius_squared, probability_scale(0.43) ** 2, rtol=1e-6)
