from __future__ import annotations

"""Helpers for grouping molecules that share a view-center key."""

from collections import defaultdict
from typing import Callable, Iterable, TypeVar

T = TypeVar("T")


def build_view_center_key_index(molecules: Iterable[T], key_for_molecule: Callable[[T], str]) -> dict[str, list[T]]:
    """Return ``view_center_key -> molecules`` while ignoring empty keys."""

    index: dict[str, list[T]] = defaultdict(list)
    for mol in molecules:
        try:
            key = str(key_for_molecule(mol) or "")
        except Exception:
            continue
        if key:
            index[key].append(mol)
    return dict(index)
