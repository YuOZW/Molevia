from __future__ import annotations

import numpy as np

from molecule_editor.core.gto_basis import build_gto_basis_from_fchk
from molecule_editor.core.gto_eval import evaluate_basis_matrix, evaluate_mo_values
from molecule_editor.core.models import Atom, Molecule


def _p_basis_molecule() -> Molecule:
    mol = Molecule(name="p", path="p.fchk", atoms=[Atom("C", 0.0, 0.0, 0.0)], read_only=True)
    mol.metadata["fchk"] = {
        "n_basis": 4,
        "fields": {
            "Number of basis functions": 4,
            "Shell types": [0, 1],
            "Number of primitives per shell": [1, 1],
            "Shell to atom map": [1, 1],
            "Primitive exponents": [1.0, 1.0],
            "Contraction coefficients": [1.0, 1.0],
        },
    }
    return mol


def test_s_function_is_largest_at_center():
    basis = build_gto_basis_from_fchk(_p_basis_molecule())
    pts_bohr = np.asarray([[0.0, 0.0, 0.0], [3.0, 0.0, 0.0]], dtype=float)
    phi = evaluate_basis_matrix(basis, pts_bohr)
    assert abs(phi[0, 0]) > abs(phi[1, 0])


def test_px_function_changes_sign_across_center():
    basis = build_gto_basis_from_fchk(_p_basis_molecule())
    # evaluate_mo_values accepts Angstrom coordinates; use a pure PX coefficient.
    pts_angstrom = np.asarray([[0.4, 0.0, 0.0], [-0.4, 0.0, 0.0]], dtype=float)
    values = evaluate_mo_values(basis, [0.0, 1.0, 0.0, 0.0], pts_angstrom)
    assert values[0] > 0.0
    assert values[1] < 0.0
