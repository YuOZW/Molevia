from __future__ import annotations

"""Gaussian-type orbital basis helpers.

The classes in this module are intentionally backend-neutral: they only depend
on NumPy and the core molecule model.  Coordinates used for GTO evaluation are
in Bohr because Gaussian FCHK primitive exponents are expressed in Bohr units.
"""

from dataclasses import dataclass
import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from molecule_editor.config.constants import BOHR_TO_ANGSTROM
from molecule_editor.core.models import Molecule

Vec3 = Tuple[float, float, float]
AngularTerm = Tuple[float, int, int, int]


class GTOBasisError(ValueError):
    """Raised when FCHK basis metadata is incomplete or unsupported."""


@dataclass(frozen=True)
class PrimitiveGaussian:
    exponent: float
    coefficient: float

    def __post_init__(self) -> None:
        if float(self.exponent) <= 0.0:
            raise GTOBasisError(f"invalid primitive exponent: {self.exponent!r}")
        object.__setattr__(self, "exponent", float(self.exponent))
        object.__setattr__(self, "coefficient", float(self.coefficient))


@dataclass(frozen=True)
class ContractedGaussian:
    center_bohr: Vec3
    atom_index: int
    shell_index: int
    function_index: int
    label: str
    angular_terms: Tuple[AngularTerm, ...]
    primitives: Tuple[PrimitiveGaussian, ...]
    shell_type: int = 0

    @property
    def angular_momentum(self) -> int:
        if not self.angular_terms:
            return 0
        return max(int(l) + int(m) + int(n) for _, l, m, n in self.angular_terms)


@dataclass(frozen=True)
class GTOBasis:
    functions: Tuple[ContractedGaussian, ...]
    n_basis_reported: int = 0
    source: str = "fchk"

    def __len__(self) -> int:
        return len(self.functions)

    @property
    def n_functions(self) -> int:
        return len(self.functions)


@dataclass(frozen=True)
class MolecularOrbitalCoefficients:
    spin: str
    index: int
    coefficients: np.ndarray
    occupation: float = 0.0
    energy_hartree: Optional[float] = None


def _double_factorial_odd(n: int) -> int:
    if n <= 0:
        return 1
    value = 1
    for k in range(n, 0, -2):
        value *= k
    return value


def cartesian_primitive_normalization(l: int, m: int, n: int, exponent: float) -> float:
    """Return normalized Cartesian Gaussian primitive prefactor.

    The formula is adequate for relative MO/density fields.  Contracted-shell
    re-normalization is not attempted because FCHK contraction coefficients are
    already tied to the original Gaussian basis conventions.
    """
    a = float(exponent)
    lx, ly, lz = int(l), int(m), int(n)
    L = lx + ly + lz
    denom = (
        _double_factorial_odd(2 * lx - 1)
        * _double_factorial_odd(2 * ly - 1)
        * _double_factorial_odd(2 * lz - 1)
        * (math.pi ** 1.5)
    )
    return math.sqrt((2.0 ** (2 * L + 1.5)) * (a ** (L + 1.5)) / denom)


def _cartesian_d_terms() -> List[Tuple[str, Tuple[AngularTerm, ...]]]:
    return [
        ("XX", ((1.0, 2, 0, 0),)),
        ("YY", ((1.0, 0, 2, 0),)),
        ("ZZ", ((1.0, 0, 0, 2),)),
        ("XY", ((1.0, 1, 1, 0),)),
        ("XZ", ((1.0, 1, 0, 1),)),
        ("YZ", ((1.0, 0, 1, 1),)),
    ]


def _pure_d_terms() -> List[Tuple[str, Tuple[AngularTerm, ...]]]:
    # Real 5D-like combinations.  Scaling is less important than nodal topology.
    return [
        ("D0", ((2.0, 0, 0, 2), (-1.0, 2, 0, 0), (-1.0, 0, 2, 0))),
        ("D+1", ((1.0, 1, 0, 1),)),
        ("D-1", ((1.0, 0, 1, 1),)),
        ("D+2", ((1.0, 2, 0, 0), (-1.0, 0, 2, 0))),
        ("D-2", ((1.0, 1, 1, 0),)),
    ]


def _cartesian_f_terms() -> List[Tuple[str, Tuple[AngularTerm, ...]]]:
    return [
        ("XXX", ((1.0, 3, 0, 0),)),
        ("YYY", ((1.0, 0, 3, 0),)),
        ("ZZZ", ((1.0, 0, 0, 3),)),
        ("XXY", ((1.0, 2, 1, 0),)),
        ("XXZ", ((1.0, 2, 0, 1),)),
        ("XYY", ((1.0, 1, 2, 0),)),
        ("YYZ", ((1.0, 0, 2, 1),)),
        ("XZZ", ((1.0, 1, 0, 2),)),
        ("YZZ", ((1.0, 0, 1, 2),)),
        ("XYZ", ((1.0, 1, 1, 1),)),
    ]


def _pure_f_terms() -> List[Tuple[str, Tuple[AngularTerm, ...]]]:
    return [
        ("F0", ((2.0, 0, 0, 3), (-3.0, 2, 0, 1), (-3.0, 0, 2, 1))),
        ("F+1", ((4.0, 1, 0, 2), (-1.0, 3, 0, 0), (-1.0, 1, 2, 0))),
        ("F-1", ((4.0, 0, 1, 2), (-1.0, 2, 1, 0), (-1.0, 0, 3, 0))),
        ("F+2", ((1.0, 2, 0, 1), (-1.0, 0, 2, 1))),
        ("F-2", ((1.0, 1, 1, 1),)),
        ("F+3", ((1.0, 3, 0, 0), (-3.0, 1, 2, 0))),
        ("F-3", ((3.0, 2, 1, 0), (-1.0, 0, 3, 0))),
    ]


def shell_function_terms(shell_type: int) -> List[Tuple[str, Tuple[AngularTerm, ...], str]]:
    """Return function terms for a Gaussian FCHK shell type.

    The third field is either ``"normal"`` or ``"sp_p"`` and selects which
    contraction coefficient array to use for SP shells.
    """
    st = int(shell_type)
    if st == 0:
        return [("S", ((1.0, 0, 0, 0),), "normal")]
    if st == 1:
        return [("PX", ((1.0, 1, 0, 0),), "normal"), ("PY", ((1.0, 0, 1, 0),), "normal"), ("PZ", ((1.0, 0, 0, 1),), "normal")]
    if st == -1:  # SP shell: one S contraction and three P contractions.
        return [("S", ((1.0, 0, 0, 0),), "normal")] + [
            ("PX", ((1.0, 1, 0, 0),), "sp_p"),
            ("PY", ((1.0, 0, 1, 0),), "sp_p"),
            ("PZ", ((1.0, 0, 0, 1),), "sp_p"),
        ]
    if st == 2:
        return [(label, terms, "normal") for label, terms in _cartesian_d_terms()]
    if st == -2:
        return [(label, terms, "normal") for label, terms in _pure_d_terms()]
    if st == 3:
        return [(label, terms, "normal") for label, terms in _cartesian_f_terms()]
    if st == -3:
        return [(label, terms, "normal") for label, terms in _pure_f_terms()]
    if st == 4:
        # Cartesian G functions are recognized but evaluated as monomial terms.
        terms: List[Tuple[str, Tuple[AngularTerm, ...], str]] = []
        labels: List[Tuple[str, Tuple[int, int, int]]] = []
        for lx in range(4, -1, -1):
            for ly in range(4 - lx, -1, -1):
                lz = 4 - lx - ly
                labels.append((f"G{lx}{ly}{lz}", (lx, ly, lz)))
        for label, (lx, ly, lz) in labels:
            terms.append((label, ((1.0, lx, ly, lz),), "normal"))
        return terms
    raise GTOBasisError(f"unsupported FCHK shell type: {shell_type}")


def shell_function_count(shell_type: int) -> int:
    return len(shell_function_terms(shell_type))


def _as_float_list(fields: Dict[str, Any], name: str) -> List[float]:
    values = fields.get(name) or []
    return [float(x) for x in values]


def _as_int_list(fields: Dict[str, Any], name: str) -> List[int]:
    values = fields.get(name) or []
    return [int(x) for x in values]


def _shell_centers_bohr(mol: Molecule, fields: Dict[str, Any], shell_to_atom: Sequence[int], n_shells: int) -> List[Vec3]:
    coords = _as_float_list(fields, "Coordinates of each shell")
    if len(coords) >= 3 * n_shells:
        return [(float(coords[3 * i]), float(coords[3 * i + 1]), float(coords[3 * i + 2])) for i in range(n_shells)]
    centers: List[Vec3] = []
    for i in range(n_shells):
        atom_index = int(shell_to_atom[i]) - 1 if i < len(shell_to_atom) else -1
        if 0 <= atom_index < len(mol.atoms):
            atom = mol.atoms[atom_index]
            centers.append((atom.x / BOHR_TO_ANGSTROM, atom.y / BOHR_TO_ANGSTROM, atom.z / BOHR_TO_ANGSTROM))
        else:
            centers.append((0.0, 0.0, 0.0))
    return centers


def build_gto_basis_from_fchk(mol: Molecule) -> GTOBasis:
    fchk = mol.metadata.get("fchk") or {}
    fields: Dict[str, Any] = fchk.get("fields") or {}
    if not fields:
        raise GTOBasisError("FCHK metadata does not contain raw fields")

    shell_types = _as_int_list(fields, "Shell types")
    primitives_per_shell = _as_int_list(fields, "Number of primitives per shell")
    shell_to_atom = _as_int_list(fields, "Shell to atom map")
    exponents = _as_float_list(fields, "Primitive exponents")
    coeffs_s = _as_float_list(fields, "Contraction coefficients")
    coeffs_sp = _as_float_list(fields, "P(S=P) Contraction coefficients")

    n_shells = len(shell_types)
    if not n_shells:
        raise GTOBasisError("FCHK basis shell metadata is missing")
    if len(primitives_per_shell) < n_shells:
        raise GTOBasisError("FCHK primitive-per-shell metadata is incomplete")
    if len(shell_to_atom) < n_shells:
        raise GTOBasisError("FCHK shell-to-atom metadata is incomplete")
    n_prims = sum(int(v) for v in primitives_per_shell[:n_shells])
    if len(exponents) < n_prims or len(coeffs_s) < n_prims:
        raise GTOBasisError("FCHK primitive exponent/coefficient arrays are incomplete")

    centers = _shell_centers_bohr(mol, fields, shell_to_atom, n_shells)
    functions: List[ContractedGaussian] = []
    prim_cursor = 0
    function_index = 0
    for shell_index, shell_type in enumerate(shell_types):
        n_prim = int(primitives_per_shell[shell_index])
        atom_index = int(shell_to_atom[shell_index]) - 1
        center = centers[shell_index]
        shell_exponents = exponents[prim_cursor:prim_cursor + n_prim]
        shell_coeffs_s = coeffs_s[prim_cursor:prim_cursor + n_prim]
        shell_coeffs_sp = coeffs_sp[prim_cursor:prim_cursor + n_prim] if len(coeffs_sp) >= prim_cursor + n_prim else shell_coeffs_s
        for label, angular_terms, coeff_kind in shell_function_terms(shell_type):
            raw_coeffs = shell_coeffs_sp if coeff_kind == "sp_p" else shell_coeffs_s
            primitives = tuple(PrimitiveGaussian(a, c) for a, c in zip(shell_exponents, raw_coeffs))
            functions.append(
                ContractedGaussian(
                    center_bohr=tuple(float(v) for v in center),
                    atom_index=atom_index,
                    shell_index=shell_index,
                    function_index=function_index,
                    label=f"{shell_index + 1}:{label}",
                    angular_terms=tuple(angular_terms),
                    primitives=primitives,
                    shell_type=int(shell_type),
                )
            )
            function_index += 1
        prim_cursor += n_prim

    reported = int(fchk.get("n_basis") or fields.get("Number of basis functions") or len(functions))
    if reported and reported != len(functions):
        raise GTOBasisError(f"basis function count mismatch: FCHK reports {reported}, built {len(functions)}")
    return GTOBasis(functions=tuple(functions), n_basis_reported=reported, source="fchk")


def orbital_coefficients_from_fchk(mol: Molecule, orbital: Dict[str, Any], basis: Optional[GTOBasis] = None) -> MolecularOrbitalCoefficients:
    fchk = mol.metadata.get("fchk") or {}
    fields: Dict[str, Any] = fchk.get("fields") or {}
    coeff_field = str(orbital.get("coefficient_field") or "Alpha MO coefficients")
    n_basis = int(fchk.get("n_basis") or fields.get("Number of basis functions") or (basis.n_functions if basis else 0))
    offset = orbital.get("coeff_offset")
    if offset is None:
        index = max(1, int(orbital.get("index") or 1))
        offset = (index - 1) * n_basis
    if not n_basis:
        raise GTOBasisError(f"MO coefficients are missing: {coeff_field}")
    start = int(offset)
    slice_getter = getattr(fields, "get_array_slice", None)
    if callable(slice_getter):
        coeff_values = slice_getter(coeff_field, start, n_basis)
    else:
        coeffs_all = fields.get(coeff_field) or []
        coeff_values = coeffs_all[start:start + n_basis]
    if not coeff_values:
        raise GTOBasisError(f"MO coefficients are missing: {coeff_field}")
    vector = np.asarray([float(v) for v in coeff_values], dtype=np.float64)
    if vector.size != n_basis:
        raise GTOBasisError(f"MO coefficient vector length mismatch: expected {n_basis}, got {vector.size}")
    if basis is not None and vector.size != basis.n_functions:
        raise GTOBasisError(f"MO coefficient vector does not match basis: {vector.size} vs {basis.n_functions}")
    return MolecularOrbitalCoefficients(
        spin=str(orbital.get("spin") or "Alpha"),
        index=int(orbital.get("index") or 1),
        coefficients=vector,
        occupation=float(orbital.get("occupation") or 0.0),
        energy_hartree=float(orbital["energy_hartree"]) if orbital.get("energy_hartree") is not None else None,
    )


def lower_triangle_to_symmetric(values: Sequence[float], n: int) -> np.ndarray:
    expected = int(n * (n + 1) // 2)
    if len(values) < expected:
        raise GTOBasisError(f"density matrix is incomplete: expected {expected}, got {len(values)}")
    mat = np.zeros((n, n), dtype=np.float64)
    cursor = 0
    # Gaussian stores lower triangle by rows: (1,1), (2,1), (2,2), ...
    for i in range(n):
        for j in range(i + 1):
            value = float(values[cursor])
            cursor += 1
            mat[i, j] = value
            mat[j, i] = value
    return mat


def density_matrix_from_fchk(mol: Molecule, basis: Optional[GTOBasis] = None, kind: str = "electron_density") -> Optional[np.ndarray]:
    fchk = mol.metadata.get("fchk") or {}
    fields: Dict[str, Any] = fchk.get("fields") or {}
    n_basis = int(fchk.get("n_basis") or fields.get("Number of basis functions") or (basis.n_functions if basis else 0))
    if n_basis <= 0:
        return None
    key_candidates = ["Total SCF Density", "SCF Density", "Total CI Density"]
    if kind == "spin_density":
        key_candidates = ["Spin SCF Density", "Spin Density", "Spin CI Density"]
    for key in key_candidates:
        raw = fields.get(key)
        if raw:
            return lower_triangle_to_symmetric([float(v) for v in raw], n_basis)
    return None
