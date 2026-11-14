from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from molecule_editor.core.models import Molecule


@dataclass(frozen=True)
class ContactFilterOptions:
    """User-facing filter options for Mercury-like contact exploration.

    The input records are the dictionaries already produced by the existing
    interaction detectors.  This module deliberately stays independent of Qt and
    VTK so it can be tested and reused by future dock widgets.
    """

    types: set[str] = field(default_factory=set)
    min_distance: float | None = None
    max_distance: float | None = None
    elements: set[str] = field(default_factory=set)
    require_intermolecular: bool | None = None
    min_angle: float | None = None
    max_angle: float | None = None
    symmetry_codes: set[str] = field(default_factory=set)
    text: str = ""

    @classmethod
    def from_strings(
        cls,
        *,
        types: Iterable[str] | str | None = None,
        elements: Iterable[str] | str | None = None,
        symmetry_codes: Iterable[str] | str | None = None,
        **kwargs: Any,
    ) -> "ContactFilterOptions":
        return cls(
            types=_parse_token_set(types),
            elements=_parse_token_set(elements),
            symmetry_codes=_parse_token_set(symmetry_codes),
            **kwargs,
        )


def _parse_token_set(value: Iterable[str] | str | None) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, str):
        raw = value.replace(";", ",").replace(" ", ",").split(",")
    else:
        raw = list(value)
    return {str(item).strip() for item in raw if str(item).strip()}


def _distance(item: Mapping[str, Any]) -> float | None:
    for key in ("distance", "h_a", "d_a", "centroid_distance"):
        value = item.get(key)
        try:
            if value is not None:
                return float(value)
        except Exception:
            continue
    return None


def _angle(item: Mapping[str, Any]) -> float | None:
    value = item.get("angle")
    try:
        return float(value) if value is not None else None
    except Exception:
        return None


def _item_symmetry_codes(item: Mapping[str, Any]) -> set[str]:
    codes: set[str] = set()
    for key in ("symmetry_code", "symop_text", "site_symmetry", "symmetry"):
        value = item.get(key)
        if value is None:
            continue
        if isinstance(value, (list, tuple, set)):
            codes.update(str(v).strip() for v in value if str(v).strip())
        else:
            codes.add(str(value).strip())
    criteria = item.get("criteria")
    if isinstance(criteria, Mapping):
        for key in ("symmetry_code", "symop_text"):
            value = criteria.get(key)
            if value:
                codes.add(str(value).strip())
    return codes


def _item_atom_indices(item: Mapping[str, Any]) -> list[int]:
    out: list[int] = []
    for key in ("atoms", "line"):
        value = item.get(key)
        if isinstance(value, (list, tuple)):
            for v in value:
                try:
                    iv = int(v)
                except Exception:
                    continue
                if iv not in out:
                    out.append(iv)
    return out


def _item_elements(mol: Molecule | None, item: Mapping[str, Any]) -> set[str]:
    if mol is None:
        return set()
    elems: set[str] = set()
    for idx in _item_atom_indices(item):
        if 0 <= idx < len(mol.atoms):
            elems.add(str(mol.atoms[idx].symbol))
    return elems


def interaction_matches(item: Mapping[str, Any], options: ContactFilterOptions, mol: Molecule | None = None) -> bool:
    kind = str(item.get("type", ""))
    if options.types and kind not in options.types:
        return False

    dist = _distance(item)
    if options.min_distance is not None and (dist is None or dist < float(options.min_distance)):
        return False
    if options.max_distance is not None and (dist is None or dist > float(options.max_distance)):
        return False

    angle = _angle(item)
    if options.min_angle is not None and (angle is None or angle < float(options.min_angle)):
        return False
    if options.max_angle is not None and (angle is None or angle > float(options.max_angle)):
        return False

    if options.require_intermolecular is not None:
        if bool(item.get("intermolecular", False)) is not bool(options.require_intermolecular):
            return False

    if options.elements:
        elems = _item_elements(mol, item)
        if not elems or elems.isdisjoint(options.elements):
            return False

    if options.symmetry_codes:
        codes = _item_symmetry_codes(item)
        if not codes or codes.isdisjoint(options.symmetry_codes):
            return False

    if options.text:
        needle = options.text.casefold()
        hay = (str(item.get("label", "")) + " " + kind).casefold()
        if needle not in hay:
            return False

    return True


def filter_interactions(
    interactions: Sequence[Mapping[str, Any]],
    options: ContactFilterOptions | None = None,
    mol: Molecule | None = None,
) -> list[dict[str, Any]]:
    opts = options or ContactFilterOptions()
    return [dict(item) for item in interactions if interaction_matches(item, opts, mol)]


def summarize_filtered_interactions(interactions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    distances: list[float] = []
    for item in interactions:
        kind = str(item.get("type", "other"))
        counts[kind] = counts.get(kind, 0) + 1
        dist = _distance(item)
        if dist is not None:
            distances.append(float(dist))
    return {
        "count": len(interactions),
        "counts_by_type": counts,
        "min_distance": min(distances) if distances else None,
        "max_distance": max(distances) if distances else None,
    }


def interactions_to_csv(interactions: Sequence[Mapping[str, Any]], mol: Molecule | None = None) -> str:
    lines = ["index,type,label,distance,angle,intermolecular,atoms,elements,symmetry_codes"]
    for idx, item in enumerate(interactions, start=1):
        atom_ids = _item_atom_indices(item)
        elems = sorted(_item_elements(mol, item))
        codes = sorted(_item_symmetry_codes(item))
        fields = [
            str(idx),
            str(item.get("type", "")),
            _csv(str(item.get("label", ""))),
            "" if _distance(item) is None else f"{float(_distance(item)):.6g}",
            "" if _angle(item) is None else f"{float(_angle(item)):.6g}",
            str(bool(item.get("intermolecular", False))),
            _csv(";".join(str(i + 1) for i in atom_ids)),
            _csv(";".join(elems)),
            _csv(";".join(codes)),
        ]
        lines.append(",".join(fields))
    return "\n".join(lines) + "\n"


def _csv(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'
