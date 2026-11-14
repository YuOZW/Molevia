from __future__ import annotations

import pytest

from molecule_editor.core.models import Atom, Molecule


def test_vtk_minimal_exports_text_mapper_for_atom_labels() -> None:
    pytest.importorskip("vtkmodules", reason="VTK is optional in lightweight CI")

    import molecule_editor.vtk_minimal as vtk

    assert hasattr(vtk, "vtkTextMapper")
    mapper = vtk.vtkTextMapper()
    mapper.SetInput("C1")
    assert mapper.GetInput() == "C1"


def test_atom_label_items_can_be_created_with_minimal_vtk_import_surface() -> None:
    pytest.importorskip("vtkmodules", reason="VTK is optional in lightweight CI")

    from molecule_editor.rendering.labels import make_label_items

    mol = Molecule(
        name="labels",
        path="labels.xyz",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.2, 0.0, 0.0)],
    )
    items = make_label_items(mol, "element")

    assert [item.index for item in items] == [0, 1]
    assert [item.mapper.GetInput() for item in items] == ["C", "O"]
    assert all(item.actor.GetMapper() is item.mapper for item in items)
