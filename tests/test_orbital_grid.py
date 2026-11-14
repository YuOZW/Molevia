from __future__ import annotations

import math

import numpy as np

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.gto_basis import build_gto_basis_from_fchk, orbital_coefficients_from_fchk
from molecule_editor.core.gto_eval import evaluate_mo_grid_values
from molecule_editor.core.orbital_grid import (
    GridSpec,
    evaluate_density_grid,
    evaluate_molecular_orbital_grid,
    grid_memory_estimate,
    molecular_orbital_grid_template,
    molecular_orbital_normalization_reference,
    grid_template,
)
from molecule_editor.rendering.volume import volume_grid_to_vtk_image
from vtkmodules.vtkFiltersCore import vtkFlyingEdges3D


def _h2_fchk_like() -> Molecule:
    mol = Molecule(name="h2", path="h2.fchk", atoms=[Atom("H", -0.37, 0.0, 0.0), Atom("H", 0.37, 0.0, 0.0)], read_only=True)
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
            # two MOs, flattened by orbital then basis function
            "Alpha MO coefficients": [c, c, c, -c],
        },
        "orbitals": [],
    }
    return mol


def test_evaluate_molecular_orbital_grid_returns_volume_grid():
    mol = _h2_fchk_like()
    orbital = {"index": 1, "rank": "HOMO", "occupation": 2.0, "coefficient_field": "Alpha MO coefficients", "coeff_offset": 0, "coeff_length": 2}
    result = evaluate_molecular_orbital_grid(mol, orbital, GridSpec(spacing=0.45, padding=1.0, max_axis_points=18))
    assert result.is_exact is True
    assert result.grid.dimensions[0] <= 18
    assert result.grid.values.size == result.grid.dimensions[0] * result.grid.dimensions[1] * result.grid.dimensions[2]
    assert max(abs(result.scalar_range[0]), abs(result.scalar_range[1])) > 0.0


def test_mo_normalization_uses_one_quality_independent_reference() -> None:
    mol = _h2_fchk_like()
    orbital = {"index": 1, "rank": "HOMO", "occupation": 2.0, "coefficient_field": "Alpha MO coefficients", "coeff_offset": 0, "coeff_length": 2}
    basis = build_gto_basis_from_fchk(mol)
    coeff = orbital_coefficients_from_fchk(mol, orbital, basis)
    reference = molecular_orbital_normalization_reference(mol, basis, coeff.coefficients)
    assert reference > 0.0

    for spacing in (0.31, 0.71):
        spec = GridSpec(spacing=spacing, padding=0.93, max_axis_points=32)
        template = molecular_orbital_grid_template(mol, spec)
        raw = evaluate_mo_grid_values(basis, coeff.coefficients, template.origin, template.axes, template.dimensions)
        result = evaluate_molecular_orbital_grid(mol, orbital, spec)
        expected = raw / reference * 0.08
        assert np.allclose(result.grid.values, expected, rtol=1.0e-6, atol=1.0e-8)


def _surface_bounds_at_isovalue(result, isovalue: float = 0.01) -> tuple[float, ...]:
    contour = vtkFlyingEdges3D()
    contour.SetInputData(volume_grid_to_vtk_image(result.grid, scalar_name="mo_normalization_regression"))
    contour.SetValue(0, isovalue)
    contour.Update()
    surface = contour.GetOutput()
    assert surface.GetNumberOfPoints() > 0
    return tuple(float(value) for value in surface.GetBounds())


def test_mo_isovalue_001_keeps_its_envelope_when_quality_changes() -> None:
    mol = _h2_fchk_like()
    orbital = {"index": 1, "rank": "HOMO", "occupation": 2.0, "coefficient_field": "Alpha MO coefficients", "coeff_offset": 0, "coeff_length": 2}
    high = evaluate_molecular_orbital_grid(mol, orbital, GridSpec(spacing=0.31, padding=0.93, max_axis_points=32))
    low = evaluate_molecular_orbital_grid(mol, orbital, GridSpec(spacing=0.71, padding=0.93, max_axis_points=32))
    high_bounds = _surface_bounds_at_isovalue(high)
    low_bounds = _surface_bounds_at_isovalue(low)
    assert max(abs(left - right) for left, right in zip(high_bounds, low_bounds)) < 0.30


def test_evaluate_density_grid_can_use_occupied_mos_when_matrix_missing():
    mol = _h2_fchk_like()
    mol.metadata["fchk"]["orbitals"] = [
        {"index": 1, "rank": "HOMO", "occupation": 2.0, "coefficient_field": "Alpha MO coefficients", "coeff_offset": 0, "coeff_length": 2, "spin": "Restricted"},
        {"index": 2, "rank": "LUMO", "occupation": 0.0, "coefficient_field": "Alpha MO coefficients", "coeff_offset": 2, "coeff_length": 2, "spin": "Restricted"},
    ]
    result = evaluate_density_grid(mol, "electron_density", GridSpec(spacing=0.5, padding=1.0, max_axis_points=16))
    assert result.kind == "electron_density"
    assert result.scalar_range[1] > 0.0
    assert result.scalar_range[0] >= 0.0


def test_occupied_mo_density_fuses_grid_evaluation_without_changing_values(monkeypatch):
    mol = _h2_fchk_like()
    orbitals = [
        {"index": 1, "occupation": 1.5, "coefficient_field": "Alpha MO coefficients", "coeff_offset": 0, "coeff_length": 2, "spin": "Restricted"},
        {"index": 2, "occupation": 0.5, "coefficient_field": "Alpha MO coefficients", "coeff_offset": 2, "coeff_length": 2, "spin": "Restricted"},
    ]
    mol.metadata["fchk"]["orbitals"] = orbitals
    spec = GridSpec(spacing=0.5, padding=1.0, max_axis_points=16)
    template = grid_template(mol, spec)
    basis = build_gto_basis_from_fchk(mol)
    expected = np.zeros(int(np.prod(template.dimensions)), dtype=np.float64)
    for orbital in orbitals:
        coeff = orbital_coefficients_from_fchk(mol, orbital, basis)
        psi = evaluate_mo_grid_values(basis, coeff.coefficients, template.origin, template.axes, template.dimensions)
        expected += float(orbital["occupation"]) * psi * psi

    def fail_per_orbital_grid(*_args, **_kwargs):
        raise AssertionError("density fallback must not evaluate one full grid per occupied MO")

    monkeypatch.setattr("molecule_editor.core.orbital_grid.evaluate_mo_grid_values", fail_per_orbital_grid)
    actual = evaluate_density_grid(mol, "electron_density", spec)
    assert np.allclose(actual.grid.values, expected, rtol=1.0e-6, atol=1.0e-8)


def test_grid_memory_estimate_has_message():
    estimate = grid_memory_estimate(_h2_fchk_like(), GridSpec(spacing=0.5, padding=1.0, max_axis_points=16), n_basis=2)
    assert estimate.voxels > 0
    assert "grid=" in estimate.message
