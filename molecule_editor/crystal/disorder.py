from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence


@dataclass(frozen=True)
class DisorderSelectionOptions:
    min_occupancy: float = 0.0
    disorder_group: str | None = None
    disorder_groups: Sequence[str] | None = None
    disorder_assembly: str | None = None
    disorder_assemblies: Sequence[str] | None = None
    include_ungrouped: bool = False
    include_unassembled: bool = False
    major_occupancy_only: bool = False


def _clean(value: object) -> str:
    return str(value if value is not None else "").strip().strip("'\"")


def _clean_value_set(values: Sequence[str] | None, fallback: str | None = None) -> set[str]:
    selected = {_clean(value) for value in (values or ()) if _clean(value)}
    if not selected and fallback:
        selected = {_clean(part) for part in str(fallback).split(",") if _clean(part)}
    return selected


def _clean_group_set(values: Sequence[str] | None, fallback: str | None) -> set[str]:
    return _clean_value_set(values, fallback)


def _occupancy(record: object) -> float:
    try:
        if isinstance(record, Mapping):
            return float(record.get("occupancy", 1.0))
        return float(getattr(record, "occupancy", 1.0))
    except Exception:
        return 1.0


def _field(record: object, name: str) -> str:
    if isinstance(record, Mapping):
        return _clean(record.get(name, ""))
    return _clean(getattr(record, name, ""))


def summarize_disorder(records: Iterable[object]) -> dict[str, Any]:
    total = 0
    partial = 0
    grouped = 0
    assemblies: dict[str, int] = {}
    groups: dict[str, int] = {}
    max_occ_by_assembly: dict[str, float] = {}
    for rec in records:
        total += 1
        occ = _occupancy(rec)
        if occ < 0.999:
            partial += 1
        assembly = _field(rec, "disorder_assembly")
        group = _field(rec, "disorder_group")
        if assembly or group:
            grouped += 1
        if assembly:
            assemblies[assembly] = assemblies.get(assembly, 0) + 1
            max_occ_by_assembly[assembly] = max(max_occ_by_assembly.get(assembly, -1.0), occ)
        if group:
            groups[group] = groups.get(group, 0) + 1
    return {
        "total_sites": total,
        "partial_occupancy_sites": partial,
        "disordered_sites": grouped,
        "assemblies": assemblies,
        "groups": groups,
        "max_occupancy_by_assembly": max_occ_by_assembly,
    }


def _matches_optional_multi_filter(value: str, selected: set[str], include_blank: bool) -> bool:
    if not selected and not include_blank:
        return True
    if value:
        return value in selected
    return bool(include_blank)


def select_records(records: Sequence[object], options: DisorderSelectionOptions) -> list[int]:
    min_occ = float(options.min_occupancy)
    groups = _clean_group_set(options.disorder_groups, options.disorder_group)
    assemblies = _clean_value_set(options.disorder_assemblies, options.disorder_assembly)
    max_by_assembly: dict[str, float] = {}
    if options.major_occupancy_only:
        for rec in records:
            assembly = _field(rec, "disorder_assembly") or _field(rec, "label")
            if assembly:
                max_by_assembly[assembly] = max(max_by_assembly.get(assembly, -1.0), _occupancy(rec))
    keep: list[int] = []
    for i, rec in enumerate(records):
        occ = _occupancy(rec)
        if occ + 1.0e-12 < min_occ:
            continue
        if not _matches_optional_multi_filter(_field(rec, "disorder_group"), groups, bool(options.include_ungrouped)):
            continue
        if not _matches_optional_multi_filter(
            _field(rec, "disorder_assembly"),
            assemblies,
            bool(options.include_unassembled),
        ):
            continue
        if options.major_occupancy_only:
            assembly = _field(rec, "disorder_assembly") or _field(rec, "label")
            if assembly and occ + 1.0e-12 < max_by_assembly.get(assembly, occ):
                continue
        keep.append(i)
    return keep
