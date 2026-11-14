from __future__ import annotations

"""Validation helpers for Gaussian/FCHK orbital grid conventions.

This module does not replace the GTO evaluator.  It provides small, testable
reports that make the current convention assumptions explicit and allow a
future high-accuracy implementation to be regression-tested against reference
cube files.
"""

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np

from molecule_editor.core.volume_analysis import assert_compatible_grids, cube_to_volume_grid
from molecule_editor.core.volumetric import VolumeGrid


SHELL_TYPE_LABELS = {
    0: "S",
    1: "P(cartesian)",
    -1: "SP",
    2: "D(cartesian 6D)",
    -2: "D(spherical 5D)",
    3: "F(cartesian 10F)",
    -3: "F(spherical 7F)",
    4: "G(cartesian 15G)",
    -4: "G(spherical 9G)",
}


@dataclass(frozen=True)
class GtoConventionReport:
    shell_types: tuple[int, ...]
    labels: tuple[str, ...]
    n_cartesian_shells: int
    n_spherical_shells: int
    unsupported_shell_types: tuple[int, ...]
    warning: str = ""

    @property
    def has_warnings(self) -> bool:
        return bool(self.warning or self.unsupported_shell_types)


def report_fchk_shell_conventions(fields_or_metadata: Mapping[str, Any]) -> GtoConventionReport:
    fields = fields_or_metadata.get("fields") if isinstance(fields_or_metadata.get("fields"), Mapping) else fields_or_metadata
    shell_types = tuple(int(v) for v in (fields.get("Shell types") or []))
    labels = tuple(SHELL_TYPE_LABELS.get(int(st), f"unknown({int(st)})") for st in shell_types)
    unsupported = tuple(sorted({int(st) for st in shell_types if int(st) not in SHELL_TYPE_LABELS}))
    n_cart = sum(1 for st in shell_types if int(st) > 0)
    n_sph = sum(1 for st in shell_types if int(st) < -1)
    warning = ""
    if unsupported:
        warning = "Unsupported shell types are present; orbital grid is a conservative preview."
    elif n_sph:
        warning = "Pure spherical shells are supported conservatively; compare against reference cube for quantitative work."
    return GtoConventionReport(shell_types, labels, n_cart, n_sph, unsupported, warning)


@dataclass(frozen=True)
class GridReferenceComparison:
    compatible: bool
    rms: float
    max_abs: float
    correlation: float
    message: str


def compare_volume_to_reference(grid: VolumeGrid, reference: VolumeGrid, *, atol: float = 1.0e-6) -> GridReferenceComparison:
    try:
        assert_compatible_grids(grid, reference, atol=atol)
    except Exception as exc:
        return GridReferenceComparison(False, float("nan"), float("nan"), float("nan"), str(exc))
    a = np.asarray(grid.values, dtype=np.float64).reshape(-1)
    b = np.asarray(reference.values, dtype=np.float64).reshape(-1)
    diff = a - b
    rms = float(np.sqrt(np.mean(diff * diff))) if diff.size else 0.0
    max_abs = float(np.max(np.abs(diff))) if diff.size else 0.0
    if a.size and float(np.std(a)) > 1.0e-15 and float(np.std(b)) > 1.0e-15:
        corr = float(np.corrcoef(a, b)[0, 1])
    else:
        corr = 1.0 if max_abs <= atol else 0.0
    return GridReferenceComparison(True, rms, max_abs, corr, f"rms={rms:.4g}, max={max_abs:.4g}, r={corr:.6f}")
