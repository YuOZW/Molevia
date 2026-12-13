from __future__ import annotations

from pathlib import Path

import numpy as np

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.custom_packing import build_packing_molecule


def _identity() -> SymmetryOperation:
    return SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")


def test_custom_packing_molecule_records_counts_and_ranges() -> None:
    crystal = CrystalStructure(
        name="custom_packing",
        path="",
        cell=UnitCell.from_parameters(10.0, 11.0, 12.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.1, 0.2, 0.3], dtype=float))],
        symmetry_ops=[_identity()],
    )

    mol = build_packing_molecule(crystal, 2, 3, 1)

    assert len(mol.atoms) == 6
    assert mol.metadata["crystal_display_mode"] == "packing_custom"
    assert mol.metadata["crystal_display_label"] == "Packing 2x3x1"
    assert mol.metadata["crystal_packing_counts"] == (2, 3, 1)
    assert mol.metadata["crystal_cell_ranges"] == ((0, 2), (0, 3), (0, 1))


def test_crystal_view_source_replaces_display_range_selector_with_packing_dialog() -> None:
    main = (
        Path("molecule_editor/gui/main_window.py").read_text(encoding="utf-8")
        + Path("molecule_editor/gui/main_window_actions.py").read_text(encoding="utf-8")
        + Path("molecule_editor/gui/main_window_menus.py").read_text(encoding="utf-8")
    )
    tools = Path("molecule_editor/gui/calculation_browser/tool_area.py").read_text(encoding="utf-8")
    actions = Path("molecule_editor/gui/main_window_crystal_actions.py").read_text(encoding="utf-8")
    prefs = Path("molecule_editor/gui/main_window_view_state.py").read_text(encoding="utf-8")

    assert "crystal_packing_display_action" in main
    assert "パッキング表示 ON/OFF" in main
    assert 'addMenu("表示範囲")' not in main
    assert 'self._tool_label("表示範囲")' not in tools
    assert "CrystalPackingDialogsMixin" in actions
    assert "結晶の既定表示範囲" not in prefs


def test_solid_adp_actor_uses_opaque_atom_material_and_point_normals() -> None:
    from vtkmodules.vtkRenderingCore import vtkProperty

    from molecule_editor.core.molecule_io import read_cif
    from molecule_editor.rendering.crystal_overlay_actors import build_thermal_ellipsoid_actor
    from molecule_editor.rendering.styles import apply_atom_material_style

    molecule = read_cif(str(Path(__file__).parent / "fixtures" / "crystal" / "disorder_adp.cif"))
    actor = build_thermal_ellipsoid_actor(molecule, color_mode="Default", style_mode="solid", probability=50)
    material = actor.GetProperty()
    default_material = vtkProperty()
    apply_atom_material_style(default_material, None, "Default")

    assert actor.GetForceOpaque()
    assert material.GetOpacity() == 1.0
    assert material.GetLighting()
    assert material.GetInterpolation() == default_material.GetInterpolation()
    assert material.GetAmbient() == default_material.GetAmbient()
    assert material.GetDiffuse() == default_material.GetDiffuse()
    assert material.GetSpecular() == default_material.GetSpecular()
    assert material.GetSpecularPower() == default_material.GetSpecularPower()

    mapper = actor.GetMapper()
    mapper.Update()
    geometry = mapper.GetInput()
    assert geometry.GetNumberOfPolys() > 0
    normals = geometry.GetPointData().GetNormals()
    assert normals is not None
    assert normals.GetNumberOfTuples() == geometry.GetNumberOfPoints()


def test_disorder_dialog_source_supports_multi_group_and_multi_assembly_with_unset() -> None:
    dialog = Path("molecule_editor/gui/crystal/disorder_dialogs.py").read_text(encoding="utf-8")

    assert "disorder group" in dialog
    assert "disorder assembly" in dialog
    assert "_UNSET_LABEL" in dialog
    assert "crystal_disorder_include_ungrouped" in dialog
    assert "crystal_disorder_include_unassembled" in dialog
    assert "disorder_assemblies=assemblies" in dialog


def test_packing_preserves_asu_relative_positions_instead_of_first_atom_unwrap() -> None:
    crystal = CrystalStructure(
        name="asu_two_fragments",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[
            CrystalSite("C1", "C", np.asarray([0.10, 0.10, 0.10], dtype=float)),
            CrystalSite("O1", "O", np.asarray([0.90, 0.90, 0.90], dtype=float)),
        ],
        symmetry_ops=[_identity()],
    )

    mol = build_packing_molecule(crystal, 1, 1, 1)
    fracs = [tuple(round(v, 2) for v in rec["frac"]) for rec in mol.metadata["crystal_instances"]]

    assert fracs == [(0.10, 0.10, 0.10), (0.90, 0.90, 0.90)]


def test_disorder_candidates_include_hidden_asymmetric_sites() -> None:
    from molecule_editor.core.models import Molecule
    from molecule_editor.crystal.disorder_candidates import all_crystal_disorder_values

    crystal = CrystalStructure(
        name="hidden_disorder",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[
            CrystalSite("C1", "C", np.asarray([0.1, 0.1, 0.1]), disorder_group="1", disorder_assembly="A"),
            CrystalSite("C2", "C", np.asarray([0.2, 0.2, 0.2]), disorder_group="2", disorder_assembly="B"),
        ],
        symmetry_ops=[_identity()],
        metadata={"disorder_summary": {"groups": {"3": 1}, "assemblies": {"C": 1}}},
    )
    mol = Molecule(
        "visible_subset",
        "",
        [],
        [],
        metadata={"crystal_structure": crystal, "crystal_instances": [{"disorder_group": "1", "disorder_assembly": "A"}]},
    )

    assert all_crystal_disorder_values(mol, "disorder_group") == ["1", "2", "3"]
    assert all_crystal_disorder_values(mol, "disorder_assembly") == ["A", "B", "C"]


def test_packing_display_source_is_checkable_on_off_action() -> None:
    main = (
        Path("molecule_editor/gui/main_window.py").read_text(encoding="utf-8")
        + Path("molecule_editor/gui/main_window_actions.py").read_text(encoding="utf-8")
        + Path("molecule_editor/gui/main_window_menus.py").read_text(encoding="utf-8")
    )
    actions = Path("molecule_editor/gui/main_window_crystal_actions.py").read_text(encoding="utf-8")
    dialog = Path("molecule_editor/gui/crystal/packing_dialogs.py").read_text(encoding="utf-8")
    tools = Path("molecule_editor/gui/calculation_browser/tool_area.py").read_text(encoding="utf-8")

    assert "setCheckable(True)" in main
    assert "パッキング表示 ON/OFF" in main
    assert "mode == \"packing_custom\"" in actions
    assert "apply_crystal_view_to_molecule(mol, \"asymmetric\")" in dialog
    assert "crystal_packing_display_action" in tools
