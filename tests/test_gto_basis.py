from __future__ import annotations

import math

import numpy as np
import pytest

from molecule_editor.core.gto_basis import build_gto_basis_from_fchk, cartesian_primitive_normalization, shell_function_count
from molecule_editor.core.models import Atom, Molecule


def _sp_molecule() -> Molecule:
    mol = Molecule(name="sp", path="sp.fchk", atoms=[Atom("C", 0.0, 0.0, 0.0)], read_only=True)
    mol.metadata["fchk"] = {
        "n_basis": 4,
        "fields": {
            "Number of basis functions": 4,
            "Shell types": [0, 1],
            "Number of primitives per shell": [1, 1],
            "Shell to atom map": [1, 1],
            "Primitive exponents": [1.0, 0.5],
            "Contraction coefficients": [1.0, 0.8],
        },
    }
    return mol


def test_shell_function_count_covers_s_p_d_f():
    assert shell_function_count(0) == 1
    assert shell_function_count(1) == 3
    assert shell_function_count(2) == 6
    assert shell_function_count(-2) == 5
    assert shell_function_count(3) == 10
    assert shell_function_count(-3) == 7


def test_build_gto_basis_from_fchk_keeps_reported_order():
    basis = build_gto_basis_from_fchk(_sp_molecule())
    assert basis.n_functions == 4
    assert [fn.label.split(":")[1] for fn in basis.functions] == ["S", "PX", "PY", "PZ"]
    assert basis.functions[0].atom_index == 0
    assert basis.functions[1].angular_terms[0][1:] == (1, 0, 0)


def test_cartesian_primitive_normalization_is_finite():
    assert cartesian_primitive_normalization(0, 0, 0, 1.0) > 0.0
    assert cartesian_primitive_normalization(1, 0, 0, 0.5) > 0.0
