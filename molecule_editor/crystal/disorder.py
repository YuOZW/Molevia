from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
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
    assembly_choices: Mapping[str, str] | None = None


def _clean(value: object) -> str:
    text = str(value if value is not None else "").strip().strip("'\"")
    return "" if text in {".", "?"} else text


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


def resolve_assembly_choices(records: Sequence[object], options: DisorderSelectionOptions) -> tuple[dict[str, str], dict[str, str]]:
    """Resolve source-assembly choices for a recorded periodic display model.

    Only groups with consistent, known occupancy can be ranked automatically.
    Source group numbers carry no occupancy-correlation claim between cells.
    """
    by_assembly: dict[str, dict[str, list[float | None]]] = {}
    for record in records:
        assembly = _field(record, "disorder_assembly")
        group = _field(record, "disorder_group")
        if not group or group == "0":
            continue
        value = record.get("occupancy") if isinstance(record, Mapping) else getattr(record, "occupancy", None)
        raw = record.get("raw_tags", {}) if isinstance(record, Mapping) else getattr(record, "raw_tags", {})
        if isinstance(raw, Mapping) and "_atom_site_occupancy" in raw and not _clean(raw["_atom_site_occupancy"]):
            value = None
        try:
            occupancy = float(value)
            if not isfinite(occupancy) or not 0 <= occupancy <= 1:
                occupancy = None
        except (TypeError, ValueError):
            occupancy = None
        by_assembly.setdefault(assembly, {}).setdefault(group, []).append(occupancy)

    selected: dict[str, str] = {}
    unresolved: dict[str, str] = {}
    explicit = dict(options.assembly_choices or {})
    for assembly, groups in by_assembly.items():
        if assembly in explicit:
            group = _clean(explicit[assembly])
            if group in groups:
                selected[assembly] = group
            else:
                unresolved[assembly] = f"指定group {group} が見つかりません"
            continue
        if not options.major_occupancy_only:
            continue
        if not assembly:
            unresolved[assembly] = "assembly未指定のため配座を確定できません"
            continue
        scores = {}
        for group, occupancies in groups.items():
            if any(value is None for value in occupancies):
                unresolved[assembly] = "occupancyが欠損または不正です"
                break
            values = [float(value) for value in occupancies]
            if max(values) - min(values) > 1e-6:
                unresolved[assembly] = "同じgroup内のoccupancyが一致しません"
                break
            scores[group] = values[0]
        if assembly in unresolved:
            continue
        largest = max(scores.values())
        winners = [group for group, occupancy in scores.items() if abs(occupancy - largest) <= 1e-6]
        if len(winners) == 1:
            selected[assembly] = winners[0]
        else:
            unresolved[assembly] = "最大occupancyが同率です。groupを指定してください"
    for assembly, group in explicit.items():
        if assembly not in by_assembly:
            unresolved[assembly] = f"指定assembly/group {assembly}/{group} が見つかりません"
    return selected, unresolved


def select_records(records: Sequence[object], options: DisorderSelectionOptions) -> list[int]:
    min_occ = float(options.min_occupancy)
    groups = _clean_group_set(options.disorder_groups, options.disorder_group)
    assemblies = _clean_value_set(options.disorder_assemblies, options.disorder_assembly)
    selected, _ = resolve_assembly_choices(records, options)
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
        assembly = _field(rec, "disorder_assembly")
        group = _field(rec, "disorder_group")
        if assembly in selected and group not in {"", "0", selected[assembly]}:
            continue
        keep.append(i)
    return keep
