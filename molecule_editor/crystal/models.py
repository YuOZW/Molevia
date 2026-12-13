from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from molecule_editor.utils.lazy_numpy import np


@dataclass
class UnitCell:
    a: float
    b: float
    c: float
    alpha: float
    beta: float
    gamma: float
    frac_to_cart: np.ndarray
    cart_to_frac: np.ndarray

    @classmethod
    def from_parameters(
        cls,
        a: float,
        b: float,
        c: float,
        alpha: float,
        beta: float,
        gamma: float,
    ) -> "UnitCell":
        ar, br, gr = np.deg2rad([alpha, beta, gamma])
        va = np.array([a, 0.0, 0.0], dtype=np.float64)
        vb = np.array([b * np.cos(gr), b * np.sin(gr), 0.0], dtype=np.float64)
        cx = c * np.cos(br)
        sy = max(float(np.sin(gr)), 1.0e-12)
        cy = c * (np.cos(ar) - np.cos(br) * np.cos(gr)) / sy
        cz2 = max(c * c - cx * cx - cy * cy, 0.0)
        vc = np.array([cx, cy, np.sqrt(cz2)], dtype=np.float64)
        matrix = np.vstack([va, vb, vc]).astype(np.float64)
        inv = np.linalg.inv(matrix)
        return cls(float(a), float(b), float(c), float(alpha), float(beta), float(gamma), matrix, inv)

    def frac_to_cartesian(self, frac: np.ndarray) -> np.ndarray:
        return np.asarray(frac, dtype=np.float64) @ self.frac_to_cart

    def cart_to_fractional(self, cart: np.ndarray) -> np.ndarray:
        return np.asarray(cart, dtype=np.float64) @ self.cart_to_frac

    def as_metadata(self) -> Dict[str, Any]:
        return {
            "a": self.a,
            "b": self.b,
            "c": self.c,
            "alpha": self.alpha,
            "beta": self.beta,
            "gamma": self.gamma,
            "frac_to_cart": self.frac_to_cart.tolist(),
        }




@dataclass
class CrystalBondRecord:
    label1: str
    label2: str
    distance: Optional[float] = None
    site_symmetry_1: Optional[str] = None
    site_symmetry_2: Optional[str] = None
    order: int = 1
    raw_tags: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CrystalHydrogenBondRecord:
    donor: str
    hydrogen: str
    acceptor: str
    distance_dh: Optional[float] = None
    distance_ha: Optional[float] = None
    distance_da: Optional[float] = None
    angle_dha: Optional[float] = None
    site_symmetry_acceptor: Optional[str] = None
    raw_tags: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CifReadWarning:
    code: str
    message: str
    severity: str = "warning"


@dataclass
class CrystalSite:
    label: str
    element: str
    frac: np.ndarray
    occupancy: float = 1.0
    disorder_assembly: Optional[str] = None
    disorder_group: Optional[str] = None
    adp_type: Optional[str] = None
    uiso: Optional[float] = None
    uij: Optional[np.ndarray] = None
    raw_tags: Dict[str, Any] = field(default_factory=dict)
    aniso_raw_tags: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SymmetryOperation:
    op_id: int
    rotation: np.ndarray
    translation: np.ndarray
    text: str

    def apply(self, frac: np.ndarray) -> np.ndarray:
        return np.asarray(frac, dtype=np.float64) @ self.rotation.T + self.translation


@dataclass
class CrystalAtomInstance:
    site_index: int
    symop_index: int
    cell_shift: Tuple[int, int, int]
    frac: np.ndarray
    cart: np.ndarray
    element: str
    label: str
    occupancy: float = 1.0
    disorder_assembly: Optional[str] = None
    disorder_group: Optional[str] = None
    uiso: Optional[float] = None
    uij: Optional[np.ndarray] = None
    disorder_assembly_shift: Optional[Tuple[int, int, int]] = None


@dataclass
class CrystalStructure:
    name: str
    path: str
    cell: UnitCell
    sites_asym: List[CrystalSite]
    symmetry_ops: List[SymmetryOperation]
    space_group_name: Optional[str] = None
    space_group_number: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    geom_bonds: List[CrystalBondRecord] = field(default_factory=list)
    geom_hbonds: List[CrystalHydrogenBondRecord] = field(default_factory=list)
    read_warnings: List[CifReadWarning] = field(default_factory=list)

    def summary_dict(self) -> Dict[str, Any]:
        metadata = {
            key: value
            for key, value in self.metadata.items()
            if not str(key).startswith("_crystal_display_molecule_cache")
        }
        return {
            "name": self.name,
            "path": self.path,
            "cell": self.cell.as_metadata(),
            "space_group_name": self.space_group_name,
            "space_group_number": self.space_group_number,
            "asymmetric_unit_atoms": len(self.sites_asym),
            "symmetry_operations": len(self.symmetry_ops),
            "geom_bonds": len(self.geom_bonds),
            "geom_hbonds": len(self.geom_hbonds),
            "read_warnings": [w.__dict__.copy() for w in self.read_warnings],
            "metadata": metadata,
        }
