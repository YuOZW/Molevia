from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Tuple

import numpy as np


Vec3 = Tuple[float, float, float]


@dataclass(frozen=True)
class VolumeGrid:
    """Backend-neutral scalar field data used by parsers and tests.

    Rendering code may convert this object to ``vtkImageData`` or another
    graphics backend.  Keeping this class free of Qt/VTK imports makes file
    parsing and chemistry tests usable in lightweight environments.
    """

    dimensions: Tuple[int, int, int]
    origin: Vec3
    axes: Tuple[Vec3, Vec3, Vec3]
    values: np.ndarray
    units: str = "angstrom"

    def __post_init__(self) -> None:
        dims = tuple(int(v) for v in self.dimensions)
        if len(dims) != 3 or any(v <= 0 for v in dims):
            raise ValueError(f"invalid volume dimensions: {self.dimensions!r}")
        flat = np.asarray(self.values, dtype=np.float32).reshape(-1)
        expected = int(dims[0] * dims[1] * dims[2])
        if flat.size != expected:
            raise ValueError(f"volume value count mismatch: expected {expected}, got {flat.size}")
        object.__setattr__(self, "dimensions", dims)
        object.__setattr__(self, "origin", tuple(float(v) for v in self.origin))
        object.__setattr__(self, "axes", tuple(tuple(float(x) for x in axis) for axis in self.axes))
        object.__setattr__(self, "values", flat)

    @property
    def scalar_range(self) -> Tuple[float, float]:
        if self.values.size == 0:
            return (0.0, 0.0)
        return (float(np.min(self.values)), float(np.max(self.values)))

    def value_at_flat_index(self, index: int) -> float:
        return float(self.values[int(index)])

    def iter_axes(self) -> Iterable[Vec3]:
        return iter(self.axes)
