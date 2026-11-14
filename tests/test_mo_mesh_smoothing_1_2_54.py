from __future__ import annotations

import math

import pytest


def _make_mo_like_image(vtk, n: int = 42, spacing: float = 0.22):
    image = vtk.vtkImageData()
    image.SetDimensions(n, n, n)
    half = 0.5 * (n - 1) * spacing
    image.SetOrigin(-half, -half, -half)
    image.SetSpacing(spacing, spacing, spacing)
    scalars = vtk.vtkFloatArray()
    scalars.SetNumberOfComponents(1)
    scalars.SetNumberOfTuples(n * n * n)
    for iz in range(n):
        z = -half + iz * spacing
        for iy in range(n):
            y = -half + iy * spacing
            for ix in range(n):
                x = -half + ix * spacing
                r1 = (x + 1.05) ** 2 + y * y + z * z
                r2 = (x - 1.05) ** 2 + y * y + z * z
                value = (x + 1.05) * math.exp(-0.68 * r1) - 0.82 * (x - 1.05) * math.exp(-0.68 * r2)
                pid = ix + n * (iy + n * iz)
                scalars.SetValue(pid, float(value))
    image.GetPointData().SetScalars(scalars)
    return image


def test_deprecated_mesh_smoothing_kwargs_are_accepted_but_ignored() -> None:
    pytest.importorskip("vtkmodules")
    import molecule_editor.vtk_minimal as vtk
    from molecule_editor.rendering.orbitals import make_cube_contour_actors

    image = _make_mo_like_image(vtk)
    baseline = make_cube_contour_actors(image, 0.08, 0.55, False)
    legacy = make_cube_contour_actors(
        image,
        0.08,
        0.55,
        False,
        mesh_smoothing=True,
        smoothing_iterations=18,
        smoothing_pass_band=0.03,
    )
    assert len(baseline) == len(legacy) == 2
    for first, second in zip(baseline, legacy):
        first_alg = first.GetMapper().GetInputAlgorithm()
        second_alg = second.GetMapper().GetInputAlgorithm()
        assert first_alg.IsA("vtkFlyingEdges3D")
        assert second_alg.IsA("vtkFlyingEdges3D")
        first_alg.Update()
        second_alg.Update()
        assert first_alg.GetOutput().GetNumberOfCells() == second_alg.GetOutput().GetNumberOfCells()


def test_cube_render_options_no_longer_enable_mesh_smoothing() -> None:
    pytest.importorskip("vtkmodules")
    import molecule_editor.vtk_minimal as vtk
    from molecule_editor.core.models import CubeData
    from molecule_editor.rendering.orbitals import make_cube_contour_actors_for_cube

    image = _make_mo_like_image(vtk)
    cube = CubeData(
        path="mo://test",
        image=image,
        scalar_range=(-1.0, 1.0),
        kind="molecular_orbital",
        render_options={"mesh_smoothing": True, "smoothing_iterations": 8, "smoothing_pass_band": 0.12},
    )
    actors = make_cube_contour_actors_for_cube(cube, 0.08, 0.55, False)
    assert len(actors) == 2
    assert actors[0].GetMapper().GetInputAlgorithm().IsA("vtkFlyingEdges3D")
    assert cube.image is image
