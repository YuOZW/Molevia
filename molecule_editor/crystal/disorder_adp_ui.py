from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.disorder import DisorderSelectionOptions, resolve_assembly_choices, select_records
from molecule_editor.crystal.models import CrystalStructure


@dataclass(frozen=True)
class DisorderComponentOption:
    component_id: str
    label: str
    assembly: str
    group: str
    count: int
    total_occupancy: float
    max_occupancy: float


@dataclass(frozen=True)
class DisorderVisibilityPlan:
    keep_indices: tuple[int, ...]
    hidden_indices: tuple[int, ...]
    selected_indices: tuple[int, ...]
    hidden_records: tuple[dict[str, Any], ...]
    component_options: tuple[DisorderComponentOption, ...]
    show_hidden_parts: bool = False
    assembly_choices: tuple[tuple[str, str], ...] = ()
    unresolved_assemblies: tuple[tuple[str, str], ...] = ()


def _clean(value: object) -> str:
    text = str(value if value is not None else "").strip().strip("'\"")
    return "" if text in {".", "?"} else text


def _record_field(record: object, name: str, default: object = "") -> Any:
    if isinstance(record, Mapping):
        return record.get(name, default)
    return getattr(record, name, default)


def _record_occupancy(record: object) -> float:
    try:
        return float(_record_field(record, "occupancy", 1.0))
    except Exception:
        return 1.0


def _record_to_dict(record: object, index: int | None = None) -> dict[str, Any]:
    data = {
        "label": _clean(_record_field(record, "label", index if index is not None else "")),
        "element": _clean(_record_field(record, "element", "")),
        "occupancy": _record_occupancy(record),
        "disorder_assembly": _clean(_record_field(record, "disorder_assembly", "")) or None,
        "disorder_group": _clean(_record_field(record, "disorder_group", "")) or None,
        "uiso": _record_field(record, "uiso", None),
        "uij": None,
    }
    uij = _record_field(record, "uij", None)
    if uij is not None:
        try:
            data["uij"] = np.asarray(uij, dtype=float).tolist()
        except Exception:
            data["uij"] = uij
    return data


def _component_id(assembly: str, group: str) -> str:
    if assembly and group:
        return f"assembly:{assembly}/group:{group}"
    if assembly:
        return f"assembly:{assembly}"
    if group:
        return f"group:{group}"
    return "ungrouped"


def build_disorder_component_options(records: Iterable[object]) -> tuple[DisorderComponentOption, ...]:
    buckets: dict[str, dict[str, Any]] = {}
    for rec in records:
        assembly = _clean(_record_field(rec, "disorder_assembly", ""))
        group = _clean(_record_field(rec, "disorder_group", ""))
        cid = _component_id(assembly, group)
        item = buckets.setdefault(
            cid,
            {"assembly": assembly, "group": group, "count": 0, "total_occupancy": 0.0, "max_occupancy": 0.0},
        )
        occ = _record_occupancy(rec)
        item["count"] += 1
        item["total_occupancy"] += occ
        item["max_occupancy"] = max(float(item["max_occupancy"]), occ)
    out: list[DisorderComponentOption] = []
    for cid, item in buckets.items():
        label_bits = []
        if item["assembly"]:
            label_bits.append(f"assembly {item['assembly']}")
        if item["group"]:
            label_bits.append(f"group {item['group']}")
        if not label_bits:
            label_bits.append("ungrouped")
        out.append(
            DisorderComponentOption(
                component_id=cid,
                label=f"{', '.join(label_bits)} ({int(item['count'])} sites, max occ {float(item['max_occupancy']):.2f})",
                assembly=str(item["assembly"]),
                group=str(item["group"]),
                count=int(item["count"]),
                total_occupancy=float(item["total_occupancy"]),
                max_occupancy=float(item["max_occupancy"]),
            )
        )
    return tuple(sorted(out, key=lambda x: (x.assembly or "~", x.group or "~", x.component_id)))


def _string_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = value.split(",")
    else:
        try:
            items = list(value)  # type: ignore[arg-type]
        except Exception:
            items = [value]
    out: list[str] = []
    for item in items:
        text = _clean(item)
        if text and text not in out:
            out.append(text)
    return out


def disorder_selection_options_from_settings(values: Mapping[str, Any]) -> DisorderSelectionOptions:
    min_occ = values.get("crystal.min_occupancy_filter")
    try:
        min_occ_value = 0.0 if min_occ is None else float(min_occ)
    except Exception:
        min_occ_value = 0.0
    return DisorderSelectionOptions(
        min_occupancy=min_occ_value,
        disorder_groups=_string_list(values.get("crystal.disorder_group_filters")),
        disorder_assemblies=_string_list(values.get("crystal.disorder_assembly_filters")),
        include_ungrouped=bool(values.get("crystal.disorder_include_ungrouped", False)),
        include_unassembled=bool(values.get("crystal.disorder_include_unassembled", False)),
        major_occupancy_only=bool(values.get("crystal.major_occupancy_only", False)),
        assembly_choices=values.get("crystal.disorder_assembly_choices") or {},
    )


def _selected_indices_for_component(records: Sequence[object], selected_component: str) -> tuple[int, ...]:
    selected = _clean(selected_component)
    if not selected:
        return tuple()
    out: list[int] = []
    for idx, rec in enumerate(records):
        cid = _component_id(_clean(_record_field(rec, "disorder_assembly", "")), _clean(_record_field(rec, "disorder_group", "")))
        if cid == selected:
            out.append(idx)
    return tuple(out)


def build_disorder_visibility_plan(records: Sequence[object], values: Mapping[str, Any]) -> DisorderVisibilityPlan:
    options = disorder_selection_options_from_settings(values)
    choices, unresolved = resolve_assembly_choices(records, options)
    keep = tuple(select_records(records, options))
    keep_set = set(keep)
    hidden = tuple(idx for idx in range(len(records)) if idx not in keep_set)
    selected = _selected_indices_for_component(records, str(values.get("crystal.selected_disorder_component", "") or ""))
    show_hidden = bool(values.get("crystal.show_hidden_disorder_parts", False))
    hidden_records = tuple(_record_to_dict(records[idx], idx) for idx in hidden) if show_hidden else tuple()
    return DisorderVisibilityPlan(
        keep_indices=keep,
        hidden_indices=hidden,
        selected_indices=selected,
        hidden_records=hidden_records,
        component_options=build_disorder_component_options(records),
        show_hidden_parts=show_hidden,
        assembly_choices=tuple(sorted(choices.items())),
        unresolved_assemblies=tuple(sorted(unresolved.items())),
    )


def disorder_adp_roundtrip_metadata(crystal: CrystalStructure) -> dict[str, Any]:
    sites: list[dict[str, Any]] = []
    for idx, site in enumerate(getattr(crystal, "sites_asym", []) or []):
        site_dict = _record_to_dict(site, idx)
        frac = _record_field(site, "frac", None)
        if frac is not None:
            try:
                site_dict["frac"] = np.asarray(frac, dtype=float).tolist()
            except Exception:
                pass
        site_dict["adp_type"] = _record_field(site, "adp_type", None)
        raw_tags = _record_field(site, "raw_tags", None)
        if isinstance(raw_tags, Mapping):
            site_dict["raw_tags"] = dict(raw_tags)
        sites.append(site_dict)
    return {
        "source": "cif",
        "crystal_name": str(getattr(crystal, "name", "") or ""),
        "path": str(getattr(crystal, "path", "") or ""),
        "sites": sites,
        "disorder_summary": dict(getattr(crystal, "metadata", {}).get("disorder_summary") or {}),
        "adp_summary": dict(getattr(crystal, "metadata", {}).get("adp_summary") or {}),
    }


def apply_disorder_adp_roundtrip_metadata(molecule: Molecule, crystal: CrystalStructure | None = None) -> dict[str, Any]:
    if crystal is None:
        crystal = molecule.metadata.get("crystal_structure") if isinstance(getattr(molecule, "metadata", None), dict) else None
    if not isinstance(crystal, CrystalStructure):
        return {}
    metadata = disorder_adp_roundtrip_metadata(crystal)
    molecule.metadata["cif_roundtrip_metadata"] = metadata
    molecule.metadata["crystal_disorder_components"] = [component.__dict__.copy() for component in build_disorder_component_options(crystal.sites_asym)]
    return metadata


__all__ = [
    "DisorderComponentOption",
    "DisorderVisibilityPlan",
    "build_disorder_component_options",
    "build_disorder_visibility_plan",
    "disorder_selection_options_from_settings",
    "disorder_adp_roundtrip_metadata",
    "apply_disorder_adp_roundtrip_metadata",
]
