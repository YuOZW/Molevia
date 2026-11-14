from __future__ import annotations

import importlib.util

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("vtkmodules") is None,
    reason="VTK is not installed",
)


def test_set_cell_array_from_legacy_vertices_without_deprecation(capfd):
    import numpy as np
    from vtkmodules.util.numpy_support import numpy_to_vtkIdTypeArray
    from vtkmodules.vtkCommonDataModel import vtkCellArray

    from molecule_editor.rendering.vtk_cells import set_cell_array_from_legacy

    legacy = np.array([[1, 0], [1, 1], [1, 2]], dtype=np.int64).ravel()
    cells = vtkCellArray()

    set_cell_array_from_legacy(cells, 3, numpy_to_vtkIdTypeArray(legacy, deep=True))

    captured = capfd.readouterr()
    assert "deprecated" not in captured.err.lower()
    assert cells.GetNumberOfCells() == 3
    assert cells.GetMaxCellSize() == 1


def test_set_cell_array_from_legacy_lines():
    import numpy as np
    from vtkmodules.util.numpy_support import numpy_to_vtkIdTypeArray
    from vtkmodules.vtkCommonDataModel import vtkCellArray

    from molecule_editor.rendering.vtk_cells import set_cell_array_from_legacy

    legacy = np.array([[2, 0, 1], [2, 2, 3]], dtype=np.int64).ravel()
    cells = vtkCellArray()

    set_cell_array_from_legacy(cells, 2, numpy_to_vtkIdTypeArray(legacy, deep=True))

    assert cells.GetNumberOfCells() == 2
    assert cells.GetMaxCellSize() == 2
