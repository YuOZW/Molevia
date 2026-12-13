from __future__ import annotations

from typing import Sequence, Tuple

from molecule_editor.utils.lazy_numpy import np


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def as_vec3(p: Sequence[float]) -> np.ndarray:
    """Return a 3D coordinate as a float64 NumPy vector."""
    arr = np.asarray(p, dtype=np.float64)
    if arr.shape != (3,):
        arr = np.reshape(arr, (3,))
    return arr


def vec3_tuple(p: Sequence[float]) -> Tuple[float, float, float]:
    v = as_vec3(p)
    return (float(v[0]), float(v[1]), float(v[2]))


def norm(v: Sequence[float]) -> float:
    return float(np.linalg.norm(as_vec3(v)))


def unit_vector(v: Sequence[float]) -> np.ndarray:
    arr = as_vec3(v)
    n = float(np.linalg.norm(arr))
    if n < 1e-12:
        return np.zeros(3, dtype=np.float64)
    return arr / n


def rodrigues_rotate(vec: Sequence[float], axis: Sequence[float], angle_rad: float) -> np.ndarray:
    k = unit_vector(axis)
    if float(np.linalg.norm(k)) < 1e-12:
        return as_vec3(vec).copy()
    v = as_vec3(vec)
    c = float(np.cos(angle_rad))
    s = float(np.sin(angle_rad))
    return v * c + np.cross(k, v) * s + k * float(np.dot(k, v)) * (1.0 - c)


def perpendicular_offset(p1: Sequence[float], p2: Sequence[float], amount: float) -> np.ndarray:
    d = unit_vector(as_vec3(p2) - as_vec3(p1))
    axis = np.cross(d, np.array([0.0, 0.0, 1.0], dtype=np.float64))
    if float(np.linalg.norm(axis)) < 1e-8:
        axis = np.cross(d, np.array([0.0, 1.0, 0.0], dtype=np.float64))
    return unit_vector(axis) * amount
