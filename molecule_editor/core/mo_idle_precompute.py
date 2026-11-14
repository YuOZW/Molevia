from __future__ import annotations

"""Planning helpers for low-priority molecular-orbital cache precomputation.

The planner is intentionally Qt-free.  It only selects the next useful orbital
records around the currently displayed orbital while preserving the spin and
coefficient identity that the interactive dialog will later use for cache keys.
"""

from typing import Any, Mapping, Sequence


def _index(record: Mapping[str, Any]) -> int | None:
    try:
        value = int(record.get("index"))
    except Exception:
        return None
    return value if value > 0 else None


def _spin_token(record: Mapping[str, Any]) -> str:
    return str(record.get("spin") or record.get("spin_label") or "").strip().lower()


def _is_restricted(record: Mapping[str, Any]) -> bool:
    token = _spin_token(record)
    return token in {"", "restricted", "制限"}


def _same_or_compatible_spin(current: Mapping[str, Any], candidate: Mapping[str, Any]) -> bool:
    current_spin = _spin_token(current)
    candidate_spin = _spin_token(candidate)
    if _is_restricted(candidate):
        return True
    if not current_spin:
        return not candidate_spin
    return candidate_spin == current_spin


def _same_coefficient_family(current: Mapping[str, Any], candidate: Mapping[str, Any]) -> bool:
    current_field = str(current.get("coefficient_field") or "")
    candidate_field = str(candidate.get("coefficient_field") or "")
    if current_field and candidate_field:
        return current_field == candidate_field
    return True


def _adapt_restricted_spin(current: Mapping[str, Any], candidate: Mapping[str, Any]) -> dict[str, Any]:
    copied = dict(candidate)
    if _is_restricted(candidate) and not _is_restricted(current):
        copied["spin"] = current.get("spin")
        copied["spin_label"] = current.get("spin_label")
        occupation = copied.get("occupation")
        if isinstance(occupation, (int, float)) and float(occupation) > 1.0:
            copied["occupation"] = float(occupation) / 2.0
    return copied


def plan_idle_mo_precompute(
    current: Mapping[str, Any],
    orbitals: Sequence[Mapping[str, Any]],
    *,
    limit: int = 4,
) -> list[dict[str, Any]]:
    """Return nearby drawable orbitals in interactive-cache priority order.

    The order alternates below and above the current orbital.  For a HOMO this
    gives HOMO-1, LUMO, HOMO-2, LUMO+1; for a LUMO it gives HOMO, LUMO+1,
    HOMO-1, LUMO+2.  Records from restricted calculations are adapted to the
    current dialog spin copy so that a future interactive request builds the
    same :class:`MoGridCacheKey`.
    """

    current_index = _index(current)
    if current_index is None or limit <= 0:
        return []

    by_index: dict[int, dict[str, Any]] = {}
    for raw in orbitals:
        candidate_index = _index(raw)
        if candidate_index is None or candidate_index == current_index:
            continue
        if not bool(raw.get("is_placeholder_drawable", False)):
            continue
        if not _same_or_compatible_spin(current, raw):
            continue
        if not _same_coefficient_family(current, raw):
            continue
        by_index.setdefault(candidate_index, _adapt_restricted_spin(current, raw))

    planned: list[dict[str, Any]] = []
    max_distance = max((abs(index - current_index) for index in by_index), default=0)
    for distance in range(1, max_distance + 1):
        for candidate_index in (current_index - distance, current_index + distance):
            candidate = by_index.pop(candidate_index, None)
            if candidate is not None:
                planned.append(candidate)
                if len(planned) >= int(limit):
                    return planned
    return planned
