from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.figure_state import FigurePresentation, crystal_label_texts, crystal_selection_indices, display_instance_ids, resolve_figure_presentation
from molecule_editor.gui.molecule_view_figure import build_figure_atoms, build_figure_bonds, contact_is_visible, instance_radius, projected_molecule


def _molecule():
    atoms = [Atom("C", 0, 0, 0), Atom("C", 1.5, 0, 0), Atom("O", 3, 0, 0), Atom("H", 4, 0, 0)]
    return Molecule(
        "mixed", "", atoms, [Bond(0, 1), Bond(1, 2), Bond(2, 3)], source_format="cif", read_only=True,
        metadata={
            "crystal_view": True,
            "crystal_instances": [
                {"site_index": index, "symop_index": 0, "cell_shift": (0, 0, 0), "label": f"X{index}", "uiso": .02}
                for index in range(4)
            ],
        },
    )


def test_render_projection_preserves_source_arrays_and_ids():
    molecule = _molecule()
    presentation = FigurePresentation(frozenset({0, 2, 3}), {}, {2: (80, 90, 100)})
    projected = projected_molecule(molecule, [2, 3], presentation)

    assert projected is not molecule
    assert projected.metadata["figure_source_indices"] == (2, 3)
    assert projected.metadata["crystal_instances"][0]["site_index"] == 2
    assert [(bond.i, bond.j) for bond in projected.bonds] == [(0, 1)]
    assert projected.metadata["atom_colors_u8"][0] == (80, 90, 100)
    assert len(molecule.atoms) == 4 and len(molecule.bonds) == 3
    assert molecule.metadata["crystal_instances"][0]["site_index"] == 0


def test_contact_visibility_uses_original_indices():
    view = SimpleNamespace(crystal_figure_presentation=FigurePresentation(frozenset({0, 2}), {}, {}))
    assert contact_is_visible(view, {"atoms": (0, 2)})
    assert not contact_is_visible(view, {"atoms": (0, 1, 2)})
    assert contact_is_visible(view, {"points": ((0, 0, 0), (1, 1, 1))})


def test_named_crystal_selections_reapply_by_condition_or_keep_fixed_images():
    molecule = _molecule()
    ids = display_instance_ids(molecule)
    dynamic = {"kind": "condition", "field": "label", "pattern": "X2"}
    fixed = {"kind": "instances", "instances": [ids[2]]}
    state = {
        "base_style": "Line", "named_selections": {"dynamic": dynamic, "fixed": fixed},
        "named_styles": {"dynamic": {"style": "VDW", "color": [50, 60, 70]}},
        "styles": {ids[2]: "Ellipsoid"}, "label_mode": "named:dynamic", "label_symmetry": True,
    }
    molecule.metadata["crystal_figure_state"] = state
    molecule.atoms.append(Atom("O", 7, 0, 0))
    records = molecule.metadata["crystal_instances"]
    records.append({**records[2], "cell_shift": (1, 0, 0), "symmetry_code": "7_655"})
    assert crystal_selection_indices(molecule, dynamic) == [2, 4]
    assert crystal_selection_indices(molecule, fixed) == [2]
    figure = resolve_figure_presentation(molecule)
    assert figure.styles[2] == "Ellipsoid" and figure.styles[4] == "VDW"
    assert figure.colors == {2: (50, 60, 70), 4: (50, 60, 70)}
    assert crystal_label_texts(molecule, state, figure.visible) == {2: "X2", 4: "X2⁽⁷_⁶⁵⁵⁾"}
    state["label_mode"] = "contact_endpoints"
    assert crystal_label_texts(molecule, state, figure.visible, [{"atoms": [0, 3, 4]}]) == {0: "X0", 4: "X2⁽⁷_⁶⁵⁵⁾"}


def test_mixed_color_size_and_opacity_keep_original_geometry():
    import vtk
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from molecule_editor.rendering.styles import atom_radius

    molecule = _molecule()
    original_positions = [atom.pos() for atom in molecule.atoms]
    source_colors = np.asarray([[10, 20, 30], [40, 50, 60], [70, 80, 90], [100, 110, 120]], dtype=np.uint8)
    molecule.metadata["atom_colors_u8"] = source_colors
    ids = display_instance_ids(molecule)
    molecule.metadata["crystal_figure_state"] = {
        "base_style": "CPK", "styles": {ids[0]: "Ellipsoid"},
        "hidden_instances": [ids[3]], "colors": {ids[2]: [120, 130, 140]},
        "sizes": {ids[0]: 4.0, ids[1]: 2.0, ids[2]: 0.5},
        "opacities": {ids[0]: 0.35, ids[1]: 0.6, ids[2]: 0.8},
    }
    view = SimpleNamespace(
        molecule=molecule, crystal_figure_presentation=resolve_figure_presentation(molecule),
        crystal_ellipsoid_visible=False, display_mode="Ball-and-stick", color_mode="Default", style_mode="Default",
        crystal_ellipsoid_style="ortep", crystal_ellipsoid_probability=50, bond_order_display_mode="Explicit",
        _figure_atom_actors=[], _figure_atom_sources=[], _figure_atom_outlines=[], atom_actor=None,
        atom_polydata=None, atom_glyph_source=None, _atom_glyph_high_quality=True, outline_emphasis_enabled=True,
        renderer=vtk.vtkRenderer(), bond_actors=[], _add_actor=lambda actor, layer: None,
    )
    build_figure_atoms(view)
    batches = {actor.figure_source_indices: actor for actor in view._figure_atom_actors if hasattr(actor, "figure_source_indices")}
    assert set(batches) == {(0,), (1,), (2,)}
    for index, scale, opacity, color in ((1, 2.0, 0.6, [40, 50, 60]), (2, 0.5, 0.8, [120, 130, 140])):
        actor = batches[(index,)]
        poly = actor.GetMapper().GetInput()
        np.testing.assert_allclose(vtk_to_numpy(poly.GetPointData().GetArray("radius")), [atom_radius(molecule.atoms[index].symbol, "CPK") * scale])
        assert vtk_to_numpy(poly.GetPointData().GetScalars()).tolist() == [color]
        assert vtk_to_numpy(poly.GetPointData().GetArray("source_atom_index")).tolist() == [index]
        assert actor.GetProperty().GetOpacity() == opacity
        assert instance_radius(view, index) == atom_radius(molecule.atoms[index].symbol, "CPK") * scale
    assert batches[(0,)].GetProperty().GetOpacity() == 0.35
    assert any(actor.GetProperty().GetOpacity() == 0.35 for actor in view._figure_atom_outlines)
    batches[(0,)].GetMapper().Update()
    original_ellipsoid_bounds = batches[(0,)].GetMapper().GetInput().GetBounds()
    view.crystal_figure_presentation.sizes[0] = 1.0
    view._figure_atom_actors.clear()
    build_figure_atoms(view)
    ellipsoid = next(actor for actor in view._figure_atom_actors if getattr(actor, "figure_source_indices", ()) == (0,))
    ellipsoid.GetMapper().Update()
    np.testing.assert_array_equal(ellipsoid.GetMapper().GetInput().GetBounds(), original_ellipsoid_bounds)
    build_figure_bonds(view)
    assert len(view.bond_actors) == 1
    bond_actor = view.bond_actors[0]
    assert bond_actor.figure_source_bonds == ((0, 1),)
    assert bond_actor.GetProperty().GetOpacity() == 0.35
    assert bond_actor.GetMapper().GetInputAlgorithm().GetRadius() == 0.055 * 1.5
    assert [atom.pos() for atom in molecule.atoms] == original_positions
    np.testing.assert_array_equal(molecule.metadata["atom_colors_u8"], source_colors)
    assert len(molecule.bonds) == 3


def test_mixed_gui_batches_keep_selection_indices_and_hidden_atoms():
    from tests.qt_test_utils import make_qt_app

    make_qt_app(require_vtk=True, disable_vtk_render=True)
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    molecule = _molecule()
    ids = display_instance_ids(molecule)
    molecule.metadata["crystal_figure_state"] = {
        "base_style": "Line", "styles": {ids[0]: "Ellipsoid", ids[2]: "CPK"},
        "hidden_instances": [ids[3]], "colors": {ids[2]: [80, 90, 100]},
    }
    view = VTKMoleculeView()
    try:
        view.set_molecule(molecule)
        assert view.molecule is molecule
        assert len(molecule.atoms) == 4 and len(molecule.bonds) == 3
        assert view.crystal_figure_presentation.visible == frozenset({0, 1, 2})
        batches = {actor.figure_representation: actor.figure_source_indices for actor in view._figure_atom_actors}
        assert batches == {"Ellipsoid": (0,), "Line": (1,), "CPK": (2,)}
        glyph = next(actor for actor in view._figure_atom_actors if actor.figure_representation == "CPK")
        array = glyph.GetMapper().GetInput().GetPointData().GetArray("source_atom_index")
        assert array.GetValue(0) == 2
        assert all(3 not in pair for actor in view.bond_actors for pair in actor.figure_source_bonds)
        view._set_selected_atoms([3, 2, 0])
        assert view.selected_atoms == [2, 0]
        view.invert_selection()
        assert view.selected_atoms == [1]
        view.select_all_atoms()
        assert view.selected_atoms == [0, 1, 2]
        assert not view.refresh_geometry_only(render=False)
        view._display_to_world = lambda x, y, z: np.array([4.0, 0.0, 5.0 - z * 10.0])
        camera = view.renderer.GetActiveCamera()
        camera.ParallelProjectionOn()
        assert view._pick_atom_by_ray(0, 0, strict=True) == -1
        molecule.metadata["crystal_figure_state"]["hidden_instances"] = [ids[1], ids[3]]
        view.refresh_scene()
        assert view._component_indices_for_atom(0) == [0]
        assert view._component_indices_for_atom(2) == [2]
        molecule.metadata.pop("crystal_figure_state")
        view.refresh_scene()
        assert view.crystal_figure_presentation is None
        view.select_all_atoms()
        assert view.selected_atoms == [0, 1, 2, 3]
    finally:
        view.close()
