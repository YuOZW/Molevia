from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple


@dataclass
class Atom:
    symbol: str
    x: float
    y: float
    z: float
    charge: float = 0.0

    def pos(self) -> Tuple[float, float, float]:
        return (self.x, self.y, self.z)

    def set_pos(self, p: Sequence[float]) -> None:
        self.x, self.y, self.z = float(p[0]), float(p[1]), float(p[2])


AROMATIC_BOND_ORDER = 4
MIN_BOND_ORDER = 1
MAX_BOND_ORDER = 4


def normalize_bond_order(order: int | float | str) -> int:
    """Return an application-supported integral bond order.

    Orders 1, 2, and 3 are conventional single/double/triple bonds.
    Order 4 is kept as the MOL/SDF aromatic or delocalized bond code.
    """
    try:
        value = int(round(float(order)))
    except Exception:
        value = 1
    return max(MIN_BOND_ORDER, min(MAX_BOND_ORDER, value))


def bond_display_line_count(order: int | float | str) -> int:
    """Number of parallel line/tube primitives used for drawing a bond."""
    value = normalize_bond_order(order)
    if value == AROMATIC_BOND_ORDER:
        return 2
    return value


def bond_effective_valence_order(order: int | float | str) -> float:
    """Valence contribution used by builder H-planning heuristics.

    MOL/SDF order 4 means aromatic/delocalized, not a true quadruple bond, so
    count it as 1.5 for valence estimation.
    """
    value = normalize_bond_order(order)
    if value == AROMATIC_BOND_ORDER:
        return 1.5
    return float(value)


@dataclass
class Bond:
    i: int
    j: int
    order: int = 1
    provenance: Optional[str] = field(default=None, compare=False)

    def __post_init__(self) -> None:
        self.i = int(self.i)
        self.j = int(self.j)
        self.order = normalize_bond_order(self.order)


@dataclass
class CubeData:
    path: str
    image: Any
    scalar_range: Tuple[float, float]
    kind: str = "scalar"
    label: str = ""
    grid: Optional[Any] = None
    render_options: Dict[str, Any] = field(default_factory=dict)

    # ``image`` is intentionally typed as Any.  Older rendering paths still use
    # vtkImageData, but the core molecule model no longer imports VTK at module
    # import time.  New parser code should attach a backend-neutral volumetric
    # grid to ``grid`` and let rendering code convert it as needed.


@dataclass
class Molecule:
    name: str
    path: str
    atoms: List[Atom]
    bonds: List[Bond] = field(default_factory=list)
    cube: Optional[CubeData] = None
    source_format: str = "xyz"
    comment: str = ""
    read_only: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)
    modified: bool = False
