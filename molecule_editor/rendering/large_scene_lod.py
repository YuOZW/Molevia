from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from molecule_editor.config.constants import (
    BOND_ORDER_DISPLAY_MODES,
    INTERACTIVE_HUGE_BOND_TUBE_SIDES,
    INTERACTIVE_HUGE_GLYPH_PHI_RESOLUTION,
    INTERACTIVE_HUGE_GLYPH_THETA_RESOLUTION,
    INTERACTIVE_LARGE_BOND_TUBE_SIDES,
    INTERACTIVE_LARGE_GLYPH_PHI_RESOLUTION,
    INTERACTIVE_LARGE_GLYPH_THETA_RESOLUTION,
    LARGE_SCENE_LOD_ATOM_THRESHOLD,
    LARGE_SCENE_LOD_BOND_THRESHOLD,
    LARGE_SCENE_LOD_HUGE_ATOM_THRESHOLD,
    LARGE_SCENE_LOD_HUGE_BOND_THRESHOLD,
)
from molecule_editor.core.models import Molecule

LargeSceneLevel = Literal["normal", "large", "huge"]


_PACKING_PREFIXES = ("packing_", "asu_symmetry_packing_")
_PACKING_EXACT = {"unit_cell", "packing_custom", "asu_symmetry_packing_custom"}


@dataclass(frozen=True)
class LargeSceneLodPolicy:
    """Effective low-cost rendering choices for very large scenes.

    The policy is intentionally conservative.  It changes only renderer input
    complexity, not the user's stored visual preferences.  High-quality export,
    normal-sized molecules, and non-packing crystal views keep their ordinary
    rendering paths.
    """

    enabled: bool
    level: LargeSceneLevel
    atom_count: int
    bond_count: int
    crystal_display_mode: str
    reason: str = ""
    atom_high_quality: bool = True
    theta_resolution: int | None = None
    phi_resolution: int | None = None
    bond_order_display_mode: str = "Explicit"
    bond_tube_sides_override: int | None = None
    outline_emphasis_enabled: bool = True
    build_interactive_bond_actor: bool = True
    build_labels: bool = True
    display_mode_override: str | None = None

    def metadata(self) -> dict[str, object]:
        return {
            "enabled": self.enabled,
            "level": self.level,
            "atom_count": self.atom_count,
            "bond_count": self.bond_count,
            "crystal_display_mode": self.crystal_display_mode,
            "reason": self.reason,
            "atom_high_quality": self.atom_high_quality,
            "theta_resolution": self.theta_resolution,
            "phi_resolution": self.phi_resolution,
            "bond_order_display_mode": self.bond_order_display_mode,
            "bond_tube_sides_override": self.bond_tube_sides_override,
            "outline_emphasis_enabled": self.outline_emphasis_enabled,
            "build_interactive_bond_actor": self.build_interactive_bond_actor,
            "build_labels": self.build_labels,
            "display_mode_override": self.display_mode_override,
        }


def is_crystal_packing_display_mode(mode: str | None) -> bool:
    value = str(mode or "").strip()
    if value in _PACKING_EXACT:
        return True
    return value.startswith(_PACKING_PREFIXES) or "_packing_" in value or value.endswith("_packing")


def large_scene_level_for_counts(atom_count: int, bond_count: int) -> LargeSceneLevel:
    atoms = max(0, int(atom_count))
    bonds = max(0, int(bond_count))
    if atoms >= LARGE_SCENE_LOD_HUGE_ATOM_THRESHOLD or bonds >= LARGE_SCENE_LOD_HUGE_BOND_THRESHOLD:
        return "huge"
    if atoms >= LARGE_SCENE_LOD_ATOM_THRESHOLD or bonds >= LARGE_SCENE_LOD_BOND_THRESHOLD:
        return "large"
    return "normal"


def should_use_large_scene_lod(atom_count: int, bond_count: int, crystal_display_mode: str | None) -> bool:
    mode = str(crystal_display_mode or "").strip()
    if mode and not is_crystal_packing_display_mode(mode):
        return False
    return large_scene_level_for_counts(atom_count, bond_count) != "normal"


def _resolution_for_level(level: LargeSceneLevel) -> tuple[int | None, int | None]:
    if level == "huge":
        return INTERACTIVE_HUGE_GLYPH_THETA_RESOLUTION, INTERACTIVE_HUGE_GLYPH_PHI_RESOLUTION
    if level == "large":
        return INTERACTIVE_LARGE_GLYPH_THETA_RESOLUTION, INTERACTIVE_LARGE_GLYPH_PHI_RESOLUTION
    return None, None


def _tube_sides_for_level(level: LargeSceneLevel) -> int | None:
    if level == "huge":
        return INTERACTIVE_HUGE_BOND_TUBE_SIDES
    if level == "large":
        return INTERACTIVE_LARGE_BOND_TUBE_SIDES
    return None


def large_scene_lod_policy_for_counts(
    *,
    atom_count: int,
    bond_count: int,
    crystal_display_mode: str | None,
    display_mode: str,
    bond_order_display_mode: str,
    outline_emphasis_enabled: bool,
    gpu_outlines_available: bool = False,
) -> LargeSceneLodPolicy:
    atoms = max(0, int(atom_count))
    bonds = max(0, int(bond_count))
    mode = str(crystal_display_mode or "")
    requested_bond_order = bond_order_display_mode if bond_order_display_mode in BOND_ORDER_DISPLAY_MODES else "Explicit"
    level = large_scene_level_for_counts(atoms, bonds)
    if level == "normal" or (mode and not is_crystal_packing_display_mode(mode)):
        return LargeSceneLodPolicy(
            enabled=False,
            level="normal",
            atom_count=atoms,
            bond_count=bonds,
            crystal_display_mode=mode,
            reason="not_large_scene" if level == "normal" else "non_packing_crystal_scene",
            atom_high_quality=True,
            bond_order_display_mode=requested_bond_order,
            outline_emphasis_enabled=bool(outline_emphasis_enabled),
            build_interactive_bond_actor=True,
            build_labels=True,
        )

    is_packing = is_crystal_packing_display_mode(mode)
    theta, phi = _resolution_for_level(level)
    # On large packing scenes, the expensive explicit aromatic/double/triple bond
    # expansion is less useful than immediate navigability.  Use a single-line
    # topology preview by default; the user's setting itself is not changed.
    effective_bond_order = "Single" if requested_bond_order == "Explicit" else requested_bond_order
    return LargeSceneLodPolicy(
        enabled=True,
        level=level,
        atom_count=atoms,
        bond_count=bonds,
        crystal_display_mode=mode,
        reason="large_crystal_packing_scene" if is_packing else "large_generic_structure",
        atom_high_quality=False,
        theta_resolution=theta,
        phi_resolution=phi,
        bond_order_display_mode=effective_bond_order,
        bond_tube_sides_override=_tube_sides_for_level(level) if is_packing and display_mode == "Ball-and-stick" else None,
        outline_emphasis_enabled=bool(outline_emphasis_enabled and gpu_outlines_available and display_mode != "Line"),
        build_interactive_bond_actor=False,
        build_labels=False,
        display_mode_override=None if is_packing else "Line",
    )


def large_scene_lod_policy(
    molecule: Molecule | None,
    *,
    display_mode: str,
    bond_order_display_mode: str,
    outline_emphasis_enabled: bool,
    gpu_outlines_available: bool = False,
) -> LargeSceneLodPolicy:
    metadata = getattr(molecule, "metadata", {}) or {}
    mode = str(metadata.get("crystal_display_mode") or "")
    atom_count = len(getattr(molecule, "atoms", []) or []) if molecule is not None else 0
    bond_count = len(getattr(molecule, "bonds", []) or []) if molecule is not None else 0
    if bool(metadata.get("_molevia_large_scene_full_quality")):
        requested_bond_order = bond_order_display_mode if bond_order_display_mode in BOND_ORDER_DISPLAY_MODES else "Explicit"
        return LargeSceneLodPolicy(
            enabled=False,
            level=large_scene_level_for_counts(atom_count, bond_count),
            atom_count=atom_count,
            bond_count=bond_count,
            crystal_display_mode=mode,
            reason="full_quality_requested",
            atom_high_quality=True,
            bond_order_display_mode=requested_bond_order,
            outline_emphasis_enabled=bool(outline_emphasis_enabled),
            build_interactive_bond_actor=True,
            build_labels=True,
        )
    return large_scene_lod_policy_for_counts(
        atom_count=atom_count,
        bond_count=bond_count,
        crystal_display_mode=mode,
        display_mode=display_mode,
        bond_order_display_mode=bond_order_display_mode,
        outline_emphasis_enabled=outline_emphasis_enabled,
        gpu_outlines_available=gpu_outlines_available,
    )


__all__ = [
    "LargeSceneLodPolicy",
    "is_crystal_packing_display_mode",
    "large_scene_level_for_counts",
    "large_scene_lod_policy",
    "large_scene_lod_policy_for_counts",
    "should_use_large_scene_lod",
]
