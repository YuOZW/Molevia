from __future__ import annotations

"""Raw asymmetric-unit symmetry expansion display helpers.

This module implements a deliberately simple crystallographic display mode:
apply each symmetry operation to the complete asymmetric unit, optionally add a
packing cell translation, do not fold atoms back into ``[0, 1)`` and do not
perform molecule-completion/unwrap.  Only exact crystallographic duplicates
from special positions are removed within each displayed packing cell.
"""

from typing import List

import numpy as np

from molecule_editor.core.models import Bond, Molecule
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalStructure

RAW_SYMMETRY_MODE = "asu_symmetry"
RAW_SYMMETRY_PACKING_MODES = frozenset(
    {
        "asu_symmetry_packing_1x1x1",
        "asu_symmetry_packing_2x2x2",
        "asu_symmetry_packing_3x3x3",
    }
)
RAW_SYMMETRY_MODES = frozenset({RAW_SYMMETRY_MODE, *RAW_SYMMETRY_PACKING_MODES})


def ranges_for_raw_symmetry_mode(mode: str) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]]:
    if mode == "asu_symmetry_packing_3x3x3":
        return ((0, 3), (0, 3), (0, 3))
    if mode == "asu_symmetry_packing_2x2x2":
        return ((0, 2), (0, 2), (0, 2))
    return ((0, 1), (0, 1), (0, 1))


def _dedup_key(site_index: int, frac: np.ndarray, display_shift: tuple[int, int, int], *, decimals: int = 5) -> tuple:
    # Coordinates are displayed without folding, but duplicate detection for
    # special positions should treat lattice-translated positions as equivalent.
    # Include the requested display cell so a 2x2x2 packing still keeps one copy
    # in each translated cell.
    folded = np.asarray(frac, dtype=np.float64) - np.floor(np.asarray(frac, dtype=np.float64))
    return (int(site_index), tuple(int(x) for x in display_shift), tuple(np.round(folded, int(decimals))))


def expand_raw_asu_symmetry_ranges(
    crystal: CrystalStructure,
    ranges: tuple[tuple[int, int], tuple[int, int], tuple[int, int]],
    *,
    deduplicate: bool = True,
) -> tuple[List[CrystalAtomInstance], tuple[tuple[int, int], tuple[int, int], tuple[int, int]], List[tuple[int, int, int]]]:
    """Expand ``ASU × symop × cell_shift`` without folding or unwrapping.

    The returned ``display_shifts`` list is parallel to ``instances`` and records
    the requested packing cell for each atom.  ``cell_shift`` on the instance is
    intentionally the same display shift; no additional shift is introduced to
    force an atom into a unit cell.
    """
    instances: List[CrystalAtomInstance] = []
    display_shifts: List[tuple[int, int, int]] = []
    seen: set[tuple] = set()
    if not crystal.sites_asym:
        return instances, ranges, display_shifts
    symops = list(crystal.symmetry_ops)
    if not symops:
        # CrystalStructure normally guarantees at least identity, but keep this
        # path robust for hand-built tests.
        from molecule_editor.crystal.models import SymmetryOperation

        symops = [SymmetryOperation(0, np.eye(3, dtype=np.float64), np.zeros(3, dtype=np.float64), "x,y,z")]

    for ia in range(int(ranges[0][0]), int(ranges[0][1])):
        for ib in range(int(ranges[1][0]), int(ranges[1][1])):
            for ic in range(int(ranges[2][0]), int(ranges[2][1])):
                display_shift = (int(ia), int(ib), int(ic))
                shift = np.asarray(display_shift, dtype=np.float64)
                for sym_idx, op in enumerate(symops):
                    for site_idx, site in enumerate(crystal.sites_asym):
                        frac = np.asarray(op.apply(site.frac), dtype=np.float64) + shift
                        if deduplicate:
                            key = _dedup_key(site_idx, frac, display_shift)
                            if key in seen:
                                continue
                            seen.add(key)
                        instances.append(
                            CrystalAtomInstance(
                                site_index=int(site_idx),
                                symop_index=int(sym_idx),
                                cell_shift=display_shift,
                                frac=frac,
                                cart=crystal.cell.frac_to_cartesian(frac),
                                element=site.element,
                                label=site.label,
                                occupancy=site.occupancy,
                                disorder_assembly=site.disorder_assembly,
                                disorder_group=site.disorder_group,
                                uiso=site.uiso,
                                uij=site.uij,
                            )
                        )
                        display_shifts.append(display_shift)
    return instances, ranges, display_shifts


def expand_raw_asu_symmetry_mode(
    crystal: CrystalStructure,
    mode: str,
    *,
    deduplicate: bool = True,
) -> tuple[List[CrystalAtomInstance], tuple[tuple[int, int], tuple[int, int], tuple[int, int]], List[tuple[int, int, int]]]:
    return expand_raw_asu_symmetry_ranges(crystal, ranges_for_raw_symmetry_mode(mode), deduplicate=deduplicate)


def build_raw_asu_symmetry_packing_molecule(
    crystal: CrystalStructure,
    a_count: int = 1,
    b_count: int = 1,
    c_count: int = 1,
    *,
    color_by_molecule: bool = False,
) -> Molecule:
    """Build a custom raw ASU-symmetry packing molecule."""
    from molecule_editor.crystal.custom_packing import _counts
    from molecule_editor.crystal.packing import _crystal_molecule_from_instances

    a, b, c = _counts(a_count, b_count, c_count)
    ranges = ((0, a), (0, b), (0, c))
    instances, ranges, display_shifts = expand_raw_asu_symmetry_ranges(crystal, ranges)
    return _crystal_molecule_from_instances(
        crystal,
        instances,
        mode="asu_symmetry_packing_custom",
        label=f"ASU対称展開 Packing {a}x{b}x{c}",
        color_by_molecule=bool(color_by_molecule),
        ranges=ranges,
        extra_metadata={
            "crystal_packing_counts": (a, b, c),
            "crystal_packing_custom": True,
            "crystal_raw_symmetry_expansion": True,
        },
        precomputed_bonds=None,  # infer bonds on the raw displayed coordinates
        instance_display_shifts=display_shifts,
    )


def apply_raw_asu_symmetry_packing_to_molecule(
    mol: Molecule,
    a_count: int = 1,
    b_count: int = 1,
    c_count: int = 1,
    *,
    color_by_molecule: bool | None = None,
) -> None:
    from molecule_editor.crystal.packing import _copy_keep_metadata

    crystal = mol.metadata.get("crystal_structure")
    if not isinstance(crystal, CrystalStructure):
        raise ValueError("現在の構造にはCrystalStructure情報がありません。")
    if color_by_molecule is None:
        color_by_molecule = bool(mol.metadata.get("crystal_color_by_molecule", False))
    _copy_keep_metadata(
        mol,
        build_raw_asu_symmetry_packing_molecule(
            crystal,
            a_count,
            b_count,
            c_count,
            color_by_molecule=bool(color_by_molecule),
        ),
    )
