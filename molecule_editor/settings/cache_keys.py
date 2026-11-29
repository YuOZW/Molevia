from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from molecule_editor.core.models import Molecule


def _normalize_range(value: object) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]] | None:
    if value is None:
        return None
    try:
        ranges = tuple(tuple(int(v) for v in pair) for pair in value)  # type: ignore[arg-type]
    except Exception:
        return None
    if len(ranges) != 3 or any(len(pair) != 2 for pair in ranges):
        return None
    normalized = []
    for start, stop in ranges:
        if stop < start:
            start, stop = stop, start
        normalized.append((int(start), int(stop)))
    return (normalized[0], normalized[1], normalized[2])


def _source_structure_id(molecule: Molecule) -> str:
    metadata = molecule.metadata if isinstance(molecule.metadata, dict) else {}
    explicit = metadata.get("display_geometry_cache_source_id") or metadata.get("crystal_source_id")
    if explicit:
        return str(explicit)
    crystal = metadata.get("crystal_structure")
    if crystal is not None:
        return f"crystal:{id(crystal)}"
    path = metadata.get("file_path") or molecule.path or ""
    name = molecule.name or ""
    return f"molecule:{path}:{name}:{id(molecule)}"


def _structure_revision(molecule: Molecule) -> int:
    metadata = molecule.metadata if isinstance(molecule.metadata, dict) else {}
    for key in ("structure_revision", "geometry_revision", "edit_revision"):
        try:
            return int(metadata.get(key, 0) or 0)
        except Exception:
            continue
    return 0


def _list_tuple(value: object) -> tuple[str, ...]:
    if value is None:
        return tuple()
    if isinstance(value, str):
        items = value.split(',')
    else:
        try:
            items = list(value)  # type: ignore[arg-type]
        except Exception:
            items = [value]
    return tuple(str(item).strip() for item in items if str(item).strip())


def _disorder_signature_from_metadata(molecule: Molecule, values: dict[str, Any] | None = None) -> tuple[Any, ...]:
    metadata = molecule.metadata if isinstance(molecule.metadata, dict) else {}
    values = values or {}
    return (
        tuple(_list_tuple(values.get("crystal.disorder_group_filters", metadata.get("crystal_disorder_group_filters") or metadata.get("crystal_disorder_group_filter")))),
        bool(values.get("crystal.disorder_include_ungrouped", metadata.get("crystal_disorder_include_ungrouped", False))),
        tuple(_list_tuple(values.get("crystal.disorder_assembly_filters", metadata.get("crystal_disorder_assembly_filters") or metadata.get("crystal_disorder_assembly_filter")))),
        tuple(sorted((values.get("crystal.disorder_assembly_choices", metadata.get("crystal_disorder_assembly_choices")) or {}).items())),
        bool(values.get("crystal.disorder_include_unassembled", metadata.get("crystal_disorder_include_unassembled", False))),
        bool(values.get("crystal.show_hidden_disorder_parts", metadata.get("crystal_show_hidden_disorder_parts", False))),
        str(values.get("crystal.selected_disorder_component", metadata.get("crystal_selected_disorder_component", "")) or ""),
    )


def _occupancy_signature(values: dict[str, Any], molecule: Molecule) -> tuple[Any, ...]:
    metadata = molecule.metadata if isinstance(molecule.metadata, dict) else {}
    return (
        bool(values.get("crystal.major_occupancy_only", metadata.get("crystal_major_occupancy_only", False))),
        values.get("crystal.min_occupancy_filter", metadata.get("crystal_min_occupancy_filter")),
    )


@dataclass(frozen=True)
class DisplayGeometryCacheKey:
    """Stable key for DisplayGeometry cache entries.

    The key deliberately excludes material-only settings such as color and
    style so packing geometry can be reused when only rendering appearance
    changes.
    """

    source_structure_id: str
    structure_revision: int
    crystal_display_mode: str
    packing_range: tuple[tuple[int, int], tuple[int, int], tuple[int, int]] | None = None
    raw_asu_symmetry: bool = False
    molecule_preserving_packing: bool = True
    disorder_filter_signature: tuple[Any, ...] = ()
    occupancy_filter_signature: tuple[Any, ...] = ()

    @classmethod
    def from_crystal_settings(
        cls,
        molecule: Molecule,
        values: dict[str, Any],
        *,
        normalized_mode: str | None = None,
        normalized_packing_range: object | None = None,
    ) -> "DisplayGeometryCacheKey":
        mode = str(normalized_mode or values.get("crystal.display_mode") or "asymmetric")
        packing_range = _normalize_range(normalized_packing_range if normalized_packing_range is not None else values.get("crystal.packing_range"))
        raw = bool(values.get("crystal.raw_asu_symmetry_expansion", str(mode).startswith("asu_symmetry"))) or str(mode).startswith("asu_symmetry")
        preserving = bool(values.get("crystal.molecule_preserving_packing", not raw))
        return cls(
            source_structure_id=_source_structure_id(molecule),
            structure_revision=_structure_revision(molecule),
            crystal_display_mode=mode,
            packing_range=packing_range,
            raw_asu_symmetry=raw,
            molecule_preserving_packing=preserving,
            disorder_filter_signature=_disorder_signature_from_metadata(molecule, values),
            occupancy_filter_signature=_occupancy_signature(values, molecule),
        )
