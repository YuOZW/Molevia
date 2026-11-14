from __future__ import annotations

import math

import numpy as np

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.orbital_grid import GridSpec, evaluate_density_grid


def _h2_fchk_like() -> Molecule:
    mol = Molecule(
        name="h2",
        path="h2.fchk",
        atoms=[Atom("H", -0.37, 0.0, 0.0), Atom("H", 0.37, 0.0, 0.0)],
        read_only=True,
    )
    c = 1.0 / math.sqrt(2.0)
    mol.metadata["fchk"] = {
        "n_basis": 2,
        "fields": {
            "Number of basis functions": 2,
            "Shell types": [0, 0],
            "Number of primitives per shell": [1, 1],
            "Shell to atom map": [1, 2],
            "Primitive exponents": [1.24, 1.24],
            "Contraction coefficients": [1.0, 1.0],
            "Alpha MO coefficients": [c, c, c, -c],
        },
        "orbitals": [
            {
                "index": 1,
                "rank": "HOMO",
                "occupation": 2.0,
                "coefficient_field": "Alpha MO coefficients",
                "coeff_offset": 0,
                "coeff_length": 2,
                "spin": "Restricted",
            }
        ],
    }
    return mol


def test_exact_electron_density_preserves_raw_scalar_values_even_when_grid_spec_normalize_is_true() -> None:
    mol = _h2_fchk_like()
    normalized_flag = evaluate_density_grid(
        mol,
        "electron_density",
        GridSpec(spacing=0.35, padding=3.0, max_axis_points=72, normalize=True),
    )
    explicit_raw = evaluate_density_grid(
        mol,
        "electron_density",
        GridSpec(spacing=0.35, padding=3.0, max_axis_points=72, normalize=False),
    )

    assert np.allclose(normalized_flag.grid.values, explicit_raw.grid.values, rtol=1.0e-6, atol=1.0e-8)
    assert normalized_flag.scalar_range[1] > 0.12
    assert normalized_flag.scalar_units == "e/bohr^3"
    assert normalized_flag.quantitative is True
    assert "e/bohr" in normalized_flag.label


def test_exact_density_cube_marks_physical_units_and_fallback_does_not() -> None:
    from molecule_editor.core.fchk_visualization import make_molecule_density_preview_cube

    exact = make_molecule_density_preview_cube(_h2_fchk_like(), "electron_density")
    assert exact.render_options["scalar_units"] == "e/bohr^3"
    assert exact.render_options["scalar_quantitative"] is True
    assert exact.render_options["density_source"] == "exact_gto"

    fallback_mol = Molecule(name="fallback", path="fallback.xyz", atoms=[Atom("H", 0.0, 0.0, 0.0)])
    fallback = make_molecule_density_preview_cube(fallback_mol, "electron_density")
    assert fallback.render_options["scalar_units"] == "relative"
    assert fallback.render_options["scalar_quantitative"] is False
    assert fallback.render_options["density_source"] == "fallback_atom_centered"
    assert "定量不可" in fallback.label
