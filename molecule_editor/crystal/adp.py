from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import erf, exp, isfinite, pi, sqrt
from typing import Iterable, Mapping, Optional, Sequence

import numpy as np

B_TO_U = 1.0 / (8.0 * np.pi * np.pi)
_U_TO_B = 8.0 * np.pi * np.pi

# sqrt(chi-square quantile for 3 degrees of freedom), commonly used to scale
# thermal ellipsoids from a U tensor to a probability surface.  Values are kept
# local to avoid a hard dependency on SciPy in this low-level module.
PROBABILITY_SCALE_3D = {
    0.50: 1.5382,
    0.90: 2.5003,
    0.95: 2.7955,
    0.99: 3.3682,
}


@dataclass(frozen=True)
class ADPValidationResult:
    label: str
    has_tensor: bool
    is_positive_definite: bool
    eigenvalues: tuple[float, float, float] | None = None
    message: str = ""


def b_to_u(value: float) -> float:
    return float(value) * B_TO_U


def u_to_b(value: float) -> float:
    return float(value) * _U_TO_B


def b_tensor_to_u(tensor: Sequence[Sequence[float]]) -> np.ndarray:
    return np.asarray(tensor, dtype=np.float64) * B_TO_U


def u_tensor_to_b(tensor: Sequence[Sequence[float]]) -> np.ndarray:
    return np.asarray(tensor, dtype=np.float64) * _U_TO_B


def tensor_from_components(values: Sequence[float], *, input_kind: str = "U") -> np.ndarray:
    if len(values) != 6:
        raise ValueError("ADP tensor requires six components: 11,22,33,12,13,23")
    v = [float(x) for x in values]
    arr = np.array(
        [[v[0], v[3], v[4]], [v[3], v[1], v[5]], [v[4], v[5], v[2]]],
        dtype=np.float64,
    )
    if str(input_kind).upper().startswith("B"):
        arr = b_tensor_to_u(arr)
    return arr


@lru_cache(maxsize=128)
def probability_scale(probability: float) -> float:
    """Return sqrt(chi-square(3).ppf(p)) without importing SciPy at startup."""
    p = float(probability)
    if not isfinite(p) or not 0.0 < p < 1.0:
        raise ValueError("ADP probability must be between 0 and 1")
    # The radius of a standard 3D normal has the Maxwell distribution.
    low, high = 0.0, 16.0
    for _ in range(64):
        radius = (low + high) / 2.0
        cumulative = erf(radius / sqrt(2.0)) - sqrt(2.0 / pi) * radius * exp(-radius * radius / 2.0)
        if cumulative < p:
            low = radius
        else:
            high = radius
    return (low + high) / 2.0


def cif_u_to_cartesian(tensor: object, lattice_rows: object) -> np.ndarray:
    """Convert CIF Uij (angstrom squared) using UnitCell's row-vector lattice."""
    lattice = np.asarray(lattice_rows, dtype=np.float64).T
    reciprocal_lengths = np.linalg.norm(np.linalg.inv(lattice), axis=1)
    basis = lattice @ np.diag(reciprocal_lengths)
    return basis @ np.asarray(tensor, dtype=np.float64) @ basis.T


def transform_cartesian_adp(tensor: object, lattice_rows: object, rotation: object) -> np.ndarray:
    """Apply a fractional-coordinate symmetry rotation to a Cartesian ADP."""
    lattice = np.asarray(lattice_rows, dtype=np.float64).T
    cart_rotation = lattice @ np.asarray(rotation, dtype=np.float64) @ np.linalg.inv(lattice)
    return cart_rotation @ np.asarray(tensor, dtype=np.float64) @ cart_rotation.T


def ellipsoid_transform(tensor: object, probability: float) -> np.ndarray:
    """Return right-handed principal axes, preserving physical eigenvalues."""
    validation = validate_uij("", tensor, eps=0.0)
    if not validation.is_positive_definite:
        raise ValueError(validation.message)
    values, vectors = np.linalg.eigh(np.asarray(tensor, dtype=np.float64))
    if np.linalg.det(vectors) < 0.0:
        vectors[:, 0] *= -1.0
    return vectors @ np.diag(np.sqrt(values) * probability_scale(probability))


def validate_uij(label: str, tensor: object, *, eps: float = 1.0e-10) -> ADPValidationResult:
    if tensor is None:
        return ADPValidationResult(str(label), False, False, None, "ADP tensor is missing")
    try:
        arr = np.asarray(tensor, dtype=np.float64)
        if arr.shape != (3, 3):
            return ADPValidationResult(str(label), True, False, None, f"ADP tensor shape is {arr.shape}, expected (3, 3)")
        if not np.isfinite(arr).all() or not np.allclose(arr, arr.T, atol=max(eps, 1.0e-12), rtol=0.0):
            return ADPValidationResult(str(label), True, False, None, "ADP tensor must be finite and symmetric")
        eig = tuple(float(x) for x in np.linalg.eigvalsh(arr))
        ok = all(x > eps for x in eig)
        return ADPValidationResult(str(label), True, bool(ok), eig, "" if ok else "ADP tensor is not positive definite")
    except Exception as exc:
        return ADPValidationResult(str(label), True, False, None, f"ADP tensor validation failed: {exc}")


def summarize_adps(sites: Iterable[object]) -> dict:
    total = 0
    anisotropic = 0
    isotropic = 0
    invalid = 0
    labels_invalid: list[str] = []
    for site in sites:
        total += 1
        label = str(getattr(site, "label", total))
        uij = getattr(site, "uij", None)
        uiso = getattr(site, "uiso", None)
        if uij is not None:
            anisotropic += 1
            result = validate_uij(label, uij)
            if not result.is_positive_definite:
                invalid += 1
                labels_invalid.append(label)
        elif uiso is not None:
            isotropic += 1
    return {
        "total_sites": total,
        "anisotropic_sites": anisotropic,
        "isotropic_sites": isotropic,
        "invalid_tensors": invalid,
        "invalid_labels": labels_invalid,
    }
