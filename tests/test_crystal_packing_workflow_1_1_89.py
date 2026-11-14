from __future__ import annotations

import numpy as np

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule
from molecule_editor.settings.dirty import clear_molecule_dirty


def _identity() -> SymmetryOperation:
    return SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")


def _two_atom_crystal(name: str = "packing") -> CrystalStructure:
    return CrystalStructure(
        name=name,
        path="",
        cell=UnitCell.from_parameters(5.0, 6.0, 7.0, 90.0, 90.0, 90.0),
        sites_asym=[
            CrystalSite("C1", "C", np.asarray([0.10, 0.10, 0.10], dtype=float)),
            CrystalSite("C2", "C", np.asarray([0.28, 0.10, 0.10], dtype=float)),
        ],
        symmetry_ops=[_identity()],
    )


def test_1_1_89_packing_3x3x3_preset_is_registered_and_applied() -> None:
    from molecule_editor.crystal.packing_workflow import apply_packing_preset_to_molecule, builtin_packing_presets

    mol = build_display_molecule(_two_atom_crystal(), "asymmetric")
    presets = {preset.preset_id: preset for preset in builtin_packing_presets()}

    assert "packing_3x3x3" in presets
    assert presets["packing_3x3x3"].counts == (3, 3, 3)

    preset = apply_packing_preset_to_molecule(mol, "packing_3x3x3")

    assert preset.preset_id == "packing_3x3x3"
    assert mol.metadata["crystal_display_mode"] == "packing_3x3x3"
    assert mol.metadata["crystal_packing_counts"] == (3, 3, 3)
    assert mol.metadata["crystal_packing_preset_id"] == "packing_3x3x3"
    assert len(mol.atoms) == 54


def test_1_1_89_selected_molecule_around_increases_displayed_structure_count() -> None:
    from molecule_editor.crystal.packing_workflow import build_selected_molecule_around_packing

    mol = build_display_molecule(_two_atom_crystal(), "packing_1x1x1")
    around = build_selected_molecule_around_packing(mol, [0], radius=6.0)

    assert around.metadata["crystal_display_mode"] == "selected_molecule_around"
    assert around.metadata["crystal_packing_preset_id"] == "selected_molecule_around"
    assert len(around.atoms) > len(mol.atoms)
    assert "Selected molecule around" in around.metadata["crystal_display_label"]


def test_1_1_89_shell_grow_records_shell_metadata_and_expands_environment() -> None:
    from molecule_editor.crystal.packing_workflow import build_shell_grown_packing

    mol = build_display_molecule(_two_atom_crystal(), "packing_1x1x1")
    grown = build_shell_grown_packing(mol, [0], shells=2, shell_radius=3.0)

    assert grown.metadata["crystal_display_mode"] == "shell_grow"
    assert grown.metadata["crystal_shell_grow_shells"] == 2
    assert grown.metadata["crystal_shell_grow_radius"] == 3.0
    assert len(grown.atoms) > len(mol.atoms)


def test_1_1_89_inactive_contact_grow_marks_dirty_without_regenerating_cache_geometry() -> None:
    from molecule_editor.crystal.packing_workflow import apply_or_mark_packing_preset

    mol = build_display_molecule(_two_atom_crystal(), "asymmetric")
    before_atoms = len(mol.atoms)
    clear_molecule_dirty(mol)

    plan = apply_or_mark_packing_preset(mol, "contact_grow", active=False, selected_indices=[0], radius=6.0, generations=2)

    assert plan.regenerate_now is False
    assert plan.dirty_categories == ("crystal_geometry",)
    assert len(mol.atoms) == before_atoms
    assert mol.metadata["crystal_display_mode"] == "asymmetric"
    assert mol.metadata["crystal_pending_packing_preset_id"] == "contact_grow"
    assert "crystal_geometry" in set(mol.metadata.get("settings_dirty_categories", []))


def test_1_1_89_view_along_axis_plan_uses_crystallographic_axes() -> None:
    from molecule_editor.crystal.packing_workflow import build_view_along_axis_plan, store_view_along_axis

    crystal = _two_atom_crystal()
    plan_a = build_view_along_axis_plan(crystal, "a")
    plan_b = build_view_along_axis_plan(crystal, "b")
    mol = build_display_molecule(crystal, "unit_cell")
    stored = store_view_along_axis(mol, "c")

    assert plan_a.axis == "a"
    assert plan_a.camera_direction == (1.0, 0.0, 0.0)
    assert plan_b.camera_direction == (0.0, 1.0, 0.0)
    assert stored.axis == "c"
    assert mol.metadata["crystal_view_axis"] == "c"
    assert mol.metadata["crystal_view_axis_plan"]["label"] == "view along c"


def test_1_1_89_packing_state_save_and_restore_roundtrip() -> None:
    from molecule_editor.crystal.packing_workflow import apply_packing_preset_to_molecule, capture_packing_state, restore_packing_state

    mol = build_display_molecule(_two_atom_crystal(), "asymmetric")
    apply_packing_preset_to_molecule(mol, "packing_2x2x2")
    state = capture_packing_state(mol)
    assert state.display_mode == "packing_2x2x2"
    assert len(mol.atoms) == 16

    apply_packing_preset_to_molecule(mol, "asu")
    assert mol.metadata["crystal_display_mode"] == "asymmetric"
    assert len(mol.atoms) == 2

    restored = restore_packing_state(mol, state.as_dict())
    assert restored.display_mode == "packing_2x2x2"
    assert mol.metadata["crystal_display_mode"] == "packing_2x2x2"
    assert len(mol.atoms) == 16
