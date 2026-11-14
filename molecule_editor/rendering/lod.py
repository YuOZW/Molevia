from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

from molecule_editor.config.constants import (
    INTERACTIVE_BOND_TUBE_LOD_ATOM_THRESHOLD,
    INTERACTIVE_BOND_TUBE_LOD_COUNT_THRESHOLD,
    INTERACTIVE_GLYPH_PHI_RESOLUTION,
    INTERACTIVE_GLYPH_THETA_RESOLUTION,
    INTERACTIVE_HUGE_BOND_TUBE_SIDES,
    INTERACTIVE_HUGE_GLYPH_PHI_RESOLUTION,
    INTERACTIVE_HUGE_GLYPH_THETA_RESOLUTION,
    INTERACTIVE_LARGE_BOND_TUBE_SIDES,
    INTERACTIVE_LARGE_GLYPH_PHI_RESOLUTION,
    INTERACTIVE_LARGE_GLYPH_THETA_RESOLUTION,
    INTERACTIVE_LOD_HUGE_ATOM_THRESHOLD,
    INTERACTIVE_LOD_HUGE_BOND_THRESHOLD,
    INTERACTIVE_LOD_LARGE_ATOM_THRESHOLD,
    INTERACTIVE_LOD_LARGE_BOND_THRESHOLD,
    STATIC_GLYPH_PHI_RESOLUTION,
    STATIC_GLYPH_THETA_RESOLUTION,
)

LodLevel = Literal["normal", "large", "huge"]


@dataclass(frozen=True)
class RenderingLodPolicy:
    """Small immutable summary of the rendering LOD selected for a molecule."""

    level: LodLevel
    atom_count: int
    bond_count: int
    interactive_atom_theta_resolution: int
    interactive_atom_phi_resolution: int
    reduce_bond_tube_resolution_during_interaction: bool
    interactive_bond_tube_sides: Optional[int]


def lod_level_for_counts(atom_count: int, bond_count: int) -> LodLevel:
    atoms = max(0, int(atom_count))
    bonds = max(0, int(bond_count))
    if atoms >= INTERACTIVE_LOD_HUGE_ATOM_THRESHOLD or bonds >= INTERACTIVE_LOD_HUGE_BOND_THRESHOLD:
        return "huge"
    if atoms >= INTERACTIVE_LOD_LARGE_ATOM_THRESHOLD or bonds >= INTERACTIVE_LOD_LARGE_BOND_THRESHOLD:
        return "large"
    return "normal"


def interactive_glyph_resolution_for_counts(atom_count: int, bond_count: int) -> tuple[int, int]:
    level = lod_level_for_counts(atom_count, bond_count)
    if level == "huge":
        return INTERACTIVE_HUGE_GLYPH_THETA_RESOLUTION, INTERACTIVE_HUGE_GLYPH_PHI_RESOLUTION
    if level == "large":
        return INTERACTIVE_LARGE_GLYPH_THETA_RESOLUTION, INTERACTIVE_LARGE_GLYPH_PHI_RESOLUTION
    return INTERACTIVE_GLYPH_THETA_RESOLUTION, INTERACTIVE_GLYPH_PHI_RESOLUTION


def glyph_resolution_for_counts(atom_count: int, bond_count: int, high_quality: bool) -> tuple[int, int]:
    if high_quality:
        return STATIC_GLYPH_THETA_RESOLUTION, STATIC_GLYPH_PHI_RESOLUTION
    return interactive_glyph_resolution_for_counts(atom_count, bond_count)


def should_reduce_bond_tubes_during_interaction(atom_count: int, bond_count: int, display_mode: str) -> bool:
    if display_mode != "Ball-and-stick":
        return False
    atoms = max(0, int(atom_count))
    bonds = max(0, int(bond_count))
    return atoms >= INTERACTIVE_BOND_TUBE_LOD_ATOM_THRESHOLD or bonds >= INTERACTIVE_BOND_TUBE_LOD_COUNT_THRESHOLD


def interactive_bond_tube_sides_for_counts(atom_count: int, bond_count: int) -> Optional[int]:
    level = lod_level_for_counts(atom_count, bond_count)
    if level == "huge":
        return INTERACTIVE_HUGE_BOND_TUBE_SIDES
    if level == "large":
        return INTERACTIVE_LARGE_BOND_TUBE_SIDES
    return None


def rendering_lod_policy(atom_count: int, bond_count: int, display_mode: str) -> RenderingLodPolicy:
    theta, phi = interactive_glyph_resolution_for_counts(atom_count, bond_count)
    tube_sides = interactive_bond_tube_sides_for_counts(atom_count, bond_count)
    reduce_tubes = bool(
        should_reduce_bond_tubes_during_interaction(atom_count, bond_count, display_mode)
        and tube_sides is not None
    )
    return RenderingLodPolicy(
        level=lod_level_for_counts(atom_count, bond_count),
        atom_count=max(0, int(atom_count)),
        bond_count=max(0, int(bond_count)),
        interactive_atom_theta_resolution=theta,
        interactive_atom_phi_resolution=phi,
        reduce_bond_tube_resolution_during_interaction=reduce_tubes,
        interactive_bond_tube_sides=tube_sides if reduce_tubes else None,
    )
