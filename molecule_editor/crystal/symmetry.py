from __future__ import annotations

import re
from fractions import Fraction
from typing import Iterable, List

import numpy as np

from molecule_editor.crystal.models import SymmetryOperation

_AXIS_INDEX = {"x": 0, "y": 1, "z": 2}


def _parse_number(token: str) -> float:
    token = token.strip()
    if not token:
        return 0.0
    try:
        if "/" in token:
            return float(Fraction(token))
        return float(token)
    except Exception:
        return 0.0


def parse_symmetry_operation(text: str, op_id: int = 0) -> SymmetryOperation:
    """Parse a CIF xyz symmetry expression such as '-x+1/2,y,z+1/2'."""
    raw = str(text).strip().strip("'\"")
    parts = [p.strip().lower().replace(" ", "") for p in raw.split(",")]
    if len(parts) != 3:
        parts = ["x", "y", "z"]
    rot = np.zeros((3, 3), dtype=np.float64)
    trans = np.zeros(3, dtype=np.float64)
    for row, expr in enumerate(parts):
        # Split into signed terms without losing the sign.
        if expr and expr[0] not in "+-":
            expr = "+" + expr
        for match in re.finditer(r"([+-])([^+-]+)", expr):
            sign = -1.0 if match.group(1) == "-" else 1.0
            term = match.group(2).strip()
            if not term:
                continue
            axis = None
            for ax in ("x", "y", "z"):
                if ax in term:
                    axis = ax
                    break
            if axis is not None:
                coeff_txt = term.replace(axis, "")
                if coeff_txt in {"", "*"}:
                    coeff = 1.0
                elif coeff_txt.endswith("*"):
                    coeff = _parse_number(coeff_txt[:-1])
                elif coeff_txt.startswith("*"):
                    coeff = _parse_number(coeff_txt[1:])
                else:
                    coeff = _parse_number(coeff_txt)
                    if coeff == 0.0 and coeff_txt:
                        coeff = 1.0
                rot[row, _AXIS_INDEX[axis]] += sign * coeff
            else:
                trans[row] += sign * _parse_number(term)
    return SymmetryOperation(op_id=op_id, rotation=rot, translation=trans, text=raw or "x,y,z")


def identity_operation() -> SymmetryOperation:
    return SymmetryOperation(0, np.eye(3, dtype=np.float64), np.zeros(3, dtype=np.float64), "x,y,z")


def parse_symmetry_operations(values: Iterable[str]) -> List[SymmetryOperation]:
    ops: List[SymmetryOperation] = []
    seen: set[tuple] = set()
    for i, value in enumerate(values):
        op = parse_symmetry_operation(value, i)
        key = (tuple(np.round(op.rotation.ravel(), 8)), tuple(np.round(op.translation % 1.0, 8)))
        if key in seen:
            continue
        seen.add(key)
        op.op_id = len(ops)
        ops.append(op)
    if not ops:
        ops.append(identity_operation())
    return ops
