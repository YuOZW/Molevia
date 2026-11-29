from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
from typing import Callable, Iterable, List

import numpy as np

from molecule_editor.crystal.models import CrystalStructure, SymmetryOperation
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


def _hall_key(name: str | None) -> str:
    return " ".join(str(name or "").split()).casefold()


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


def _gemmi_spacegroup_values(name: str | None, number: int | None, hall: str | None) -> tuple[str, ...]:
    try:
        import gemmi  # type: ignore
    except Exception:
        return ()
    hall_key = _hall_key(hall)
    sg = next((group for group in gemmi.spacegroup_table() if _hall_key(group.hall) == hall_key), None) if hall_key else None
    clean = _clean_name(name)
    if sg is None and clean:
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


def generated_space_group_symmetry_values(name: str | None, number: int | None, *, hall: str | None = None) -> SpaceGroupSymmetryResult:
    values = _gemmi_spacegroup_values(name, number, hall)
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
    trans = tuple(float(x) for x in np.round(np.asarray(op.translation, dtype=float) % 1.0, 8) % 1.0)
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
    *,
    cif_ids: Iterable[str] | None = None,
    hall: str | None = None,
) -> tuple[List[SymmetryOperation], dict[str, object]]:
    generated = generated_space_group_symmetry_values(name, number, hall=hall)
    raw_cif_values = tuple(str(v) for v in cif_values if str(v).strip())
    raw_ids = tuple(cif_ids) if cif_ids is not None else tuple(str(i) for i in range(1, len(raw_cif_values) + 1))
    explicit = []
    invalid_ids = []
    for source_id, text in zip(raw_ids, raw_cif_values, strict=True):
        op = parse_symmetry_operation(text)
        if text.count(",") != 2 or not np.isclose(abs(np.linalg.det(op.rotation)), 1.0):
            invalid_ids.append(source_id)
            continue
        explicit.append((str(source_id), op))

    generated_ops = normalize_symmetry_operations(generated.values) if generated.generated else []
    generated_keys = {_op_key(op) for op in generated_ops}
    # An incomplete but consistent operation list may be filled by the table.
    # Different representatives must keep the CIF setting of the coordinates.
    conflict = bool(generated_ops) and any(_op_key(op) not in generated_keys for _, op in explicit)
    metadata: dict[str, object] = {
        "symmetry_generation_source": generated.source,
        "cif_symmetry_operations": [{"id": source_id, "text": value} for source_id, value in zip(raw_ids, raw_cif_values, strict=True)],
        "cif_symmetry_invalid_operation_ids": invalid_ids,
    }
    if conflict or (explicit and not generated_ops):
        ops = normalize_symmetry_operations(op.text for _, op in explicit)
        metadata["symmetry_source"] = "cif_operation_list" if conflict else "cif_operation_list_fallback"
        if conflict:
            metadata["symmetry_setting_conflict"] = True
            metadata["symmetry_generation_warning"] = "空間群の標準設定とCIFの対称操作が一致しないため、CIFの対称操作を使用しました。"
        else:
            metadata["symmetry_generation_warning"] = "空間群名/番号から対称操作を生成できなかったため、CIF内の操作リストを使用しました。"
    elif generated_ops:
        ops = generated_ops
        metadata["symmetry_source"] = "space_group_generated"
    else:
        ops = [identity_operation()]
        metadata["symmetry_source"] = "identity_fallback"
        metadata["symmetry_generation_warning"] = "有効な対称操作を解決できなかったためidentityのみを使用しました。"

    if raw_cif_values:
        by_key = {_op_key(op): index for index, op in enumerate(ops)}
        references = {}
        duplicate_ids = {source_id for source_id, count in Counter(raw_ids).items() if count > 1}
        for source_id, op in explicit:
            if source_id in duplicate_ids or not source_id.isdecimal():
                continue
            index = by_key[_op_key(op)]
            shift = [int(x) for x in np.rint(op.translation - ops[index].translation)]
            references[source_id] = (index, shift)
        metadata["cif_symmetry_references"] = references
        metadata["cif_symmetry_duplicate_operation_ids"] = sorted(duplicate_ids)
    return ops, metadata


def parse_cif_symmetry_reference(code: object) -> tuple[int, tuple[int, int, int]] | None:
    """Return the one-based CIF operation ID and cell translation."""
    match = re.fullmatch(r"([1-9]\d*)(?:\s*_\s*(\d)(\d)(\d))?", str(code or "").strip().strip("'\""))
    if match is None:
        return None
    op_id, x, y, z = match.groups()
    return int(op_id), (int(x or 5) - 5, int(y or 5) - 5, int(z or 5) - 5)


def resolve_cif_symmetry_reference(crystal: CrystalStructure, code: object) -> tuple[int, tuple[int, int, int]] | None:
    """Resolve a CIF code to an index in the display operations and a shift."""
    if str(code or "").strip().strip("'\"") == ".":
        return 0, (0, 0, 0)
    parsed = parse_cif_symmetry_reference(code)
    if parsed is None:
        return None
    source_id, shift = parsed
    references = crystal.metadata.get("cif_symmetry_references")
    if references is None:
        index = source_id - 1
        return (index, shift) if index < len(crystal.symmetry_ops) else None
    resolved = references.get(str(source_id))
    if resolved is None:
        return None
    index, offset = resolved
    return index, (shift[0] + offset[0], shift[1] + offset[1], shift[2] + offset[2])


def display_symmetry_code_formatter(crystal: CrystalStructure) -> Callable[[int, tuple[int, int, int]], str]:
    """Format display images using CIF references whenever they can encode the image."""
    declared = crystal.metadata.get("cif_symmetry_references")
    references: dict[int, list[tuple[str, tuple[int, int, int]]]] = {}
    if declared is None:
        references = {index: [(str(index + 1), (0, 0, 0))] for index in range(len(crystal.symmetry_ops))}
    else:
        for code, (index, offset) in declared.items():
            if parse_cif_symmetry_reference(code) is not None:
                references.setdefault(index, []).append((code, tuple(offset)))

    def format_code(index: int, shift: tuple[int, int, int]) -> str:
        for code, offset in references.get(index, ()):
            digits = tuple(value - origin + 5 for value, origin in zip(shift, offset))
            if all(0 <= digit <= 9 for digit in digits):
                return f"{code}_{digits[0]}{digits[1]}{digits[2]}"
        operation = crystal.symmetry_ops[index].text if 0 <= index < len(crystal.symmetry_ops) else f"op {index + 1}"
        return f"{operation} [{shift[0]:+d},{shift[1]:+d},{shift[2]:+d}]"

    return format_code
