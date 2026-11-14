from __future__ import annotations

from molecule_editor.config import constants as c
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.rendering.large_scene_lod import (
    is_crystal_packing_display_mode,
    large_scene_level_for_counts,
    large_scene_lod_policy,
    large_scene_lod_policy_for_counts,
    should_use_large_scene_lod,
)


def _chain(n_atoms: int, *, mode: str = "packing_2x2x2") -> Molecule:
    atoms = [Atom("C", float(i), 0.0, 0.0) for i in range(n_atoms)]
    bonds = [Bond(i, i + 1, 1) for i in range(n_atoms - 1)]
    return Molecule("large", "", atoms, bonds, metadata={"crystal_display_mode": mode})


def test_packing_mode_detection_covers_builtin_and_custom_modes() -> None:
    assert is_crystal_packing_display_mode("packing_1x1x1")
    assert is_crystal_packing_display_mode("asu_symmetry_packing_3x3x3")
    assert is_crystal_packing_display_mode("packing_custom")
    assert is_crystal_packing_display_mode("asu_symmetry_packing_custom")
    assert is_crystal_packing_display_mode("unit_cell")
    assert not is_crystal_packing_display_mode("asymmetric")
    assert not is_crystal_packing_display_mode("")


def test_large_scene_level_uses_static_thresholds() -> None:
    assert large_scene_level_for_counts(c.LARGE_SCENE_LOD_ATOM_THRESHOLD - 1, 0) == "normal"
    assert large_scene_level_for_counts(c.LARGE_SCENE_LOD_ATOM_THRESHOLD, 0) == "large"
    assert large_scene_level_for_counts(0, c.LARGE_SCENE_LOD_BOND_THRESHOLD) == "large"
    assert large_scene_level_for_counts(c.LARGE_SCENE_LOD_HUGE_ATOM_THRESHOLD, 0) == "huge"
    assert large_scene_level_for_counts(0, c.LARGE_SCENE_LOD_HUGE_BOND_THRESHOLD) == "huge"


def test_large_scene_lod_requires_large_packing_scene() -> None:
    assert should_use_large_scene_lod(c.LARGE_SCENE_LOD_ATOM_THRESHOLD, 0, "packing_1x1x1")
    assert not should_use_large_scene_lod(c.LARGE_SCENE_LOD_ATOM_THRESHOLD, 0, "asymmetric")
    assert not should_use_large_scene_lod(c.LARGE_SCENE_LOD_ATOM_THRESHOLD - 1, 0, "packing_1x1x1")


def test_large_scene_policy_chooses_low_cost_rendering_inputs() -> None:
    policy = large_scene_lod_policy_for_counts(
        atom_count=11_448,
        bond_count=11_447,
        crystal_display_mode="packing_2x2x2",
        display_mode="Ball-and-stick",
        bond_order_display_mode="Explicit",
        outline_emphasis_enabled=True,
    )

    assert policy.enabled is True
    assert policy.level == "huge"
    assert policy.atom_high_quality is False
    assert policy.theta_resolution == c.INTERACTIVE_HUGE_GLYPH_THETA_RESOLUTION
    assert policy.phi_resolution == c.INTERACTIVE_HUGE_GLYPH_PHI_RESOLUTION
    assert policy.bond_order_display_mode == "Single"
    assert policy.bond_tube_sides_override == c.INTERACTIVE_HUGE_BOND_TUBE_SIDES
    assert policy.outline_emphasis_enabled is False
    assert policy.build_interactive_bond_actor is False
    assert policy.metadata()["reason"] == "large_crystal_packing_scene"


def test_non_large_or_non_packing_policy_preserves_user_settings() -> None:
    policy = large_scene_lod_policy_for_counts(
        atom_count=11_448,
        bond_count=11_447,
        crystal_display_mode="asymmetric",
        display_mode="Ball-and-stick",
        bond_order_display_mode="Explicit",
        outline_emphasis_enabled=True,
    )

    assert policy.enabled is False
    assert policy.atom_high_quality is True
    assert policy.bond_order_display_mode == "Explicit"
    assert policy.outline_emphasis_enabled is True
    assert policy.build_interactive_bond_actor is True


def test_molecule_policy_reads_crystal_display_mode_from_metadata() -> None:
    mol = _chain(c.LARGE_SCENE_LOD_ATOM_THRESHOLD + 2, mode="packing_3x3x3")

    policy = large_scene_lod_policy(
        mol,
        display_mode="Ball-and-stick",
        bond_order_display_mode="Explicit",
        outline_emphasis_enabled=True,
    )

    assert policy.enabled is True
    assert policy.atom_count == len(mol.atoms)
    assert policy.bond_count == len(mol.bonds)
    assert policy.crystal_display_mode == "packing_3x3x3"
