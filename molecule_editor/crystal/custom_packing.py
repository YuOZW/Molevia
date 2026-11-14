from __future__ import annotations

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.models import CrystalStructure


def _counts(a_count: int, b_count: int, c_count: int) -> tuple[int, int, int]:
    return tuple(max(1, min(8, int(value))) for value in (a_count, b_count, c_count))  # type: ignore[return-value]


def build_packing_molecule(
    crystal: CrystalStructure,
    a_count: int = 1,
    b_count: int = 1,
    c_count: int = 1,
    *,
    color_by_molecule: bool = False,
) -> Molecule:
    from molecule_editor.crystal.molecular_packing import expand_complete_packing_ranges
    from molecule_editor.crystal.packing import _crystal_molecule_from_instances

    a, b, c = _counts(a_count, b_count, c_count)
    ranges = ((0, a), (0, b), (0, c))
    instances, ranges, bonds, display_shifts = expand_complete_packing_ranges(crystal, ranges)
    return _crystal_molecule_from_instances(
        crystal,
        instances,
        mode="packing_custom",
        label=f"Packing {a}x{b}x{c}",
        color_by_molecule=bool(color_by_molecule),
        ranges=ranges,
        extra_metadata={"crystal_packing_counts": (a, b, c), "crystal_packing_custom": True},
        precomputed_bonds=bonds,
        instance_display_shifts=display_shifts,
    )


def apply_crystal_packing_to_molecule(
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
        build_packing_molecule(
            crystal,
            a_count,
            b_count,
            c_count,
            color_by_molecule=bool(color_by_molecule),
        ),
    )
