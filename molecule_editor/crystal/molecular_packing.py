from __future__ import annotations

from typing import List

from molecule_editor.core.models import Bond
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalStructure
from molecule_editor.crystal.symmetry_images import flatten_images, generate_asu_images, ranges_for_packing_mode


def expand_complete_packing_ranges(
    crystal: CrystalStructure,
    ranges: tuple[tuple[int, int], tuple[int, int], tuple[int, int]],
) -> tuple[List[CrystalAtomInstance], tuple[tuple[int, int], tuple[int, int], tuple[int, int]], List[Bond], List[tuple[int, int, int]]]:
    """Build a molecule-preserving packing view for an explicit cell range."""
    from molecule_editor.crystal import packing as p

    images = generate_asu_images(crystal, ranges)
    instances, display_shifts = flatten_images(images)
    bonds = p.infer_display_bonds(instances, crystal=crystal, use_geom_bonds=(len(instances) <= 15000))
    return instances, ranges, bonds, display_shifts


def expand_complete_packing_molecules(
    crystal: CrystalStructure,
    mode: str,
) -> tuple[List[CrystalAtomInstance], tuple[tuple[int, int], tuple[int, int], tuple[int, int]], List[Bond], List[tuple[int, int, int]]]:
    """Build unit-cell/packing views by direct ASU symmetry expansion.

    Earlier molecule-complete packing first created a padded search supercell and
    then recovered complete molecules by covalent-component traversal.  That is
    useful for boundary-split fragments, but large CIFs can exceed the candidate
    atom limit before anything is displayed.  Packing views are now generated in
    the display range directly: each asymmetric-unit image is transformed by one
    symmetry operation and translated as a whole into the target cell.  This
    keeps molecular ASUs intact and avoids a separate completion search.
    """
    return expand_complete_packing_ranges(crystal, ranges_for_packing_mode(mode))
