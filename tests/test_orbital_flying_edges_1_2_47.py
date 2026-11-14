from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_orbital_pipeline_uses_direct_flying_edges_without_mesh_postprocessing() -> None:
    actors_text = (ROOT / "molecule_editor" / "rendering" / "orbitals.py").read_text(encoding="utf-8")
    pipeline_text = (ROOT / "molecule_editor" / "rendering" / "orbital_isosurface.py").read_text(encoding="utf-8")
    combined = actors_text + "\n" + pipeline_text
    assert "vtkFlyingEdges3D" in pipeline_text
    assert "vtkContourFilter" not in combined
    assert "vtkWindowedSincPolyDataFilter" not in combined
    assert "vtkPolyDataNormals" not in combined
    assert "ComputeNormalsOn" in pipeline_text


def test_vtk_minimal_exports_flying_edges() -> None:
    text = (ROOT / "molecule_editor" / "vtk_minimal.py").read_text(encoding="utf-8")
    assert "vtkFlyingEdges3D" in text


def test_positive_and_negative_flying_edges_surfaces_when_vtk_available() -> None:
    pytest.importorskip("vtkmodules")
    import molecule_editor.vtk_minimal as vtk
    from molecule_editor.rendering.orbitals import make_cube_contour_actors

    image = vtk.vtkImageData()
    image.SetDimensions(5, 5, 5)
    image.SetOrigin(-2.0, -2.0, -2.0)
    image.SetSpacing(1.0, 1.0, 1.0)
    scalars = vtk.vtkFloatArray()
    scalars.SetNumberOfComponents(1)
    scalars.SetNumberOfTuples(125)
    for iz in range(5):
        for iy in range(5):
            for ix in range(5):
                pid = ix + 5 * (iy + 5 * iz)
                x, y, z = ix - 2.0, iy - 2.0, iz - 2.0
                scalars.SetValue(pid, float(x * (4.0 - (x * x + y * y + z * z))))
    image.GetPointData().SetScalars(scalars)

    actors = make_cube_contour_actors(image, 0.5, 0.6, False)
    assert len(actors) == 2
    for actor in actors:
        mapper = actor.GetMapper()
        algorithm = mapper.GetInputAlgorithm()
        assert algorithm.IsA("vtkFlyingEdges3D")
        algorithm.Update()
        assert algorithm.GetOutput().GetNumberOfCells() > 0
