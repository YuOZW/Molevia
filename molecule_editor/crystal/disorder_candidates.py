from __future__ import annotations

from typing import Iterable


def record_values(records: Iterable[object], key: str) -> list[str]:
    values: set[str] = set()
    for rec in records:
        if isinstance(rec, dict):
            value = str(rec.get(key, "") or "").strip().strip("'\"")
        else:
            value = str(getattr(rec, key, "") or "").strip().strip("'\"")
        if value:
            values.add(value)
    return sorted(values)


def all_crystal_disorder_values(mol, key: str) -> list[str]:  # noqa: ANN001
    records = list(getattr(mol, "metadata", {}).get("crystal_instances") or [])
    crystal = getattr(mol, "metadata", {}).get("crystal_structure")
    records.extend(getattr(crystal, "sites_asym", []) or [])
    summary = getattr(crystal, "metadata", {}).get("disorder_summary", {}) if crystal is not None else {}
    if isinstance(summary, dict):
        if key == "disorder_group":
            records.extend({"disorder_group": value} for value in (summary.get("groups") or {}).keys())
        elif key == "disorder_assembly":
            records.extend({"disorder_assembly": value} for value in (summary.get("assemblies") or {}).keys())
    return record_values(records, key)
