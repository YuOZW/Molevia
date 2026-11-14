from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List

import numpy as np

from molecule_editor.crystal.models import SymmetryOperation
from molecule_editor.crystal.symmetry import identity_operation, parse_symmetry_operation, parse_symmetry_operations


@dataclass(frozen=True)
class SpaceGroupSymmetryResult:
    values: tuple[str, ...]
    source: str
    generated: bool


def _clean_name(name: str | None) -> str:
    return str(name or "").strip().strip("'\"")


def _normalized_key(name: str | None) -> str:
    return _clean_name(name).replace(" ", "").replace("_", "").lower()


_FALLBACKS_BY_NAME: dict[str, tuple[str, ...]] = {
    "p1": ("x,y,z",),
    "p-1": ("x,y,z", "-x,-y,-z"),
    "p21": ("x,y,z", "-x,y+1/2,-z"),
    "p21/c": ("x,y,z", "-x,y+1/2,-z+1/2", "-x,-y,-z", "x,-y+1/2,z+1/2"),
    "p21/n": ("x,y,z", "-x+1/2,y+1/2,-z+1/2", "-x,-y,-z", "x+1/2,-y+1/2,z+1/2"),
    "c2/c": (
        "x,y,z", "-x,y,-z+1/2", "-x,-y,-z", "x,-y,z+1/2",
        "x+1/2,y+1/2,z", "-x+1/2,y+1/2,-z+1/2", "-x+1/2,-y+1/2,-z", "x+1/2,-y+1/2,z+1/2",
    ),
    "pbca": ("x,y,z", "-x+1/2,-y,z+1/2", "-x,y+1/2,-z+1/2", "x+1/2,-y+1/2,-z", "-x,-y,-z", "x+1/2,y,-z+1/2", "x,-y+1/2,z+1/2", "-x+1/2,y+1/2,z"),
}

_FALLBACKS_BY_NUMBER: dict[int, tuple[str, ...]] = {
    1: _FALLBACKS_BY_NAME["p1"],
    2: _FALLBACKS_BY_NAME["p-1"],
    14: _FALLBACKS_BY_NAME["p21/c"],
    61: _FALLBACKS_BY_NAME["pbca"],
}


def _gemmi_spacegroup_values(name: str | None, number: int | None) -> tuple[str, ...]:
    try:
        import gemmi  # type: ignore
    except Exception:
        return ()
    sg = None
    clean = _clean_name(name)
    if clean:
        for candidate in (clean, clean.replace(" ", "")):
            try:
                sg = gemmi.find_spacegroup_by_name(candidate)
            except Exception:
                sg = None
            if sg is not None:
                break
    if sg is None and number:
        try:
            sg = gemmi.SpaceGroup(int(number))
        except Exception:
            sg = None
    if sg is None:
        return ()
    values: list[str] = []
    try:
        ops = sg.operations()
    except Exception:
        return ()
    for op in ops:
        try:
            text = str(op.triplet()).strip()
        except Exception:
            text = ""
        if text:
            values.append(text)
    return tuple(values)


def generated_space_group_symmetry_values(name: str | None, number: int | None) -> SpaceGroupSymmetryResult:
    values = _gemmi_spacegroup_values(name, number)
    if values:
        return SpaceGroupSymmetryResult(values, "gemmi space-group table", True)
    key = _normalized_key(name)
    if key in _FALLBACKS_BY_NAME:
        return SpaceGroupSymmetryResult(_FALLBACKS_BY_NAME[key], "built-in space-group fallback", True)
    if number in _FALLBACKS_BY_NUMBER:
        return SpaceGroupSymmetryResult(_FALLBACKS_BY_NUMBER[int(number)], "built-in space-group fallback", True)
    return SpaceGroupSymmetryResult((), "unavailable", False)


def _op_key(op: SymmetryOperation) -> tuple[tuple[float, ...], tuple[float, ...]]:
    rot = tuple(float(x) for x in np.round(np.asarray(op.rotation, dtype=float).ravel(), 8))
    trans = tuple(float(x) for x in np.round(np.asarray(op.translation, dtype=float) % 1.0, 8))
    return rot, trans


def _identity_key() -> tuple[tuple[float, ...], tuple[float, ...]]:
    return _op_key(identity_operation())


def normalize_symmetry_operations(values: Iterable[str]) -> List[SymmetryOperation]:
    ops = parse_symmetry_operations(values)
    seen: set[tuple[tuple[float, ...], tuple[float, ...]]] = set()
    unique: list[SymmetryOperation] = []
    for op in ops:
        key = _op_key(op)
        if key in seen:
            continue
        seen.add(key)
        unique.append(op)
    identity = parse_symmetry_operation("x,y,z", 0)
    identity_key = _identity_key()
    non_identity = [op for op in unique if _op_key(op) != identity_key]
    ordered = [identity] + non_identity
    for i, op in enumerate(ordered):
        op.op_id = i
    return ordered


def resolve_space_group_symmetry(
    name: str | None,
    number: int | None,
    cif_values: Iterable[str] = (),
) -> tuple[List[SymmetryOperation], dict[str, object]]:
    generated = generated_space_group_symmetry_values(name, number)
    raw_cif_values = tuple(str(v) for v in cif_values if str(v).strip())
    if generated.generated and generated.values:
        ops = normalize_symmetry_operations(generated.values)
        return ops, {
            "symmetry_source": "space_group_generated",
            "symmetry_generation_source": generated.source,
            "cif_symmetry_operations_ignored_for_packing": list(raw_cif_values),
        }
    if raw_cif_values:
        ops = normalize_symmetry_operations(raw_cif_values)
        return ops, {
            "symmetry_source": "cif_operation_list_fallback",
            "symmetry_generation_source": generated.source,
            "symmetry_generation_warning": "空間群名/番号から対称操作を生成できなかったため、CIF内の操作リストを使用しました。",
        }
    ops = normalize_symmetry_operations(["x,y,z"])
    return ops, {
        "symmetry_source": "identity_fallback",
        "symmetry_generation_source": generated.source,
        "symmetry_generation_warning": "空間群名/番号から対称操作を生成できず、CIF内の操作リストも無かったためidentityのみを使用しました。",
    }
