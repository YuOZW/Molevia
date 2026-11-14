from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.core.gto_basis import ContractedGaussian, GTOBasis, PrimitiveGaussian
from molecule_editor.core.gto_eval import evaluate_mo_values, evaluate_quadratic_form_values
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.native import native_module
from molecule_editor.native.gto import evaluate_mo_values_native, evaluate_quadratic_values_native
from molecule_editor.crystal.packing import connected_components
from molecule_editor.crystal.analysis import detect_short_contacts


def _native_or_skip():
    native = native_module()
    if native is None:
        pytest.skip("Molevia native extension is not built in this environment")
    return native


def test_native_esp_matches_python_formula() -> None:
    native = _native_or_skip()
    coords = np.array([[0.0, 0.0, 0.0], [1.2, 0.0, 0.0]], dtype=np.float64)
    charges = np.array([1.0, -0.5], dtype=np.float64)
    points = np.array([[0.2, 0.1, 0.0], [2.0, -0.2, 0.3]], dtype=np.float64)
    softening = 0.2
    dielectric = 2.0
    scale = 1.3
    actual = native.esp_point_charges(coords, charges, points, softening, dielectric, scale)
    expected = np.zeros(points.shape[0], dtype=np.float64)
    for q, xyz in zip(charges, coords):
        diff = points - xyz[None, :]
        expected += q / (dielectric * np.sqrt(np.sum(diff * diff, axis=1) + softening * softening))
    expected *= scale
    assert np.allclose(actual, expected, rtol=1e-12, atol=1e-12)


def _small_basis() -> GTOBasis:
    return GTOBasis(
        (
            ContractedGaussian((0.0, 0.0, 0.0), 0, 0, 0, "S", ((1.0, 0, 0, 0),), (PrimitiveGaussian(0.5, 1.2),)),
            ContractedGaussian((0.1, 0.0, 0.0), 0, 1, 1, "PX", ((1.0, 1, 0, 0),), (PrimitiveGaussian(0.4, 0.8), PrimitiveGaussian(1.1, 0.2))),
        )
    )


def test_native_gto_mo_matches_python() -> None:
    _native_or_skip()
    basis = _small_basis()
    points = np.array([[0.0, 0.0, 0.0], [0.4, -0.2, 0.1], [1.0, 0.0, 0.0]], dtype=np.float64)
    coeff = np.array([0.7, -0.25], dtype=np.float64)
    actual = evaluate_mo_values_native(basis, coeff, points)
    expected = evaluate_mo_values(basis, coeff, points, cancel_check=lambda: False)
    assert actual is not None
    assert np.allclose(actual, expected, rtol=1e-12, atol=1e-12)


def test_native_gto_quadratic_matches_python() -> None:
    _native_or_skip()
    basis = _small_basis()
    points = np.array([[0.0, 0.0, 0.0], [0.4, -0.2, 0.1], [1.0, 0.0, 0.0]], dtype=np.float64)
    matrix = np.array([[1.0, 0.1], [0.1, 0.5]], dtype=np.float64)
    actual = evaluate_quadratic_values_native(basis, matrix, points)
    expected = evaluate_quadratic_form_values(basis, matrix, points, cancel_check=lambda: False)
    assert actual is not None
    assert np.allclose(actual, expected, rtol=1e-12, atol=1e-12)


def test_native_connected_components_matches_expected() -> None:
    _native_or_skip()
    assert connected_components(6, [Bond(0, 1, 1), Bond(1, 2, 1), Bond(4, 5, 1)]) == [0, 0, 0, 1, 2, 2]


def test_native_short_contact_records_are_used() -> None:
    _native_or_skip()
    mol = Molecule(
        "contacts",
        "",
        [Atom("C", 0.0, 0.0, 0.0), Atom("O", 2.4, 0.0, 0.0), Atom("H", 8.0, 0.0, 0.0)],
        [],
    )
    contacts = detect_short_contacts(mol, tolerance=0.10, max_results=10)
    assert contacts
    assert contacts[0]["type"] == "short_contact"
    assert contacts[0]["atoms"] == (0, 1)


def test_quick_clean_uses_native_without_breaking_result() -> None:
    _native_or_skip()
    from molecule_editor.core.geometry_cleaner import quick_clean_geometry

    mol = Molecule(
        "clean",
        "",
        [Atom("C", 0.0, 0.0, 0.0), Atom("C", 2.0, 0.0, 0.0), Atom("H", 0.0, 1.0, 0.0)],
        [Bond(0, 1, 1), Bond(0, 2, 1)],
    )
    coords, report = quick_clean_geometry(mol, max_iterations=3)
    assert coords.shape == (3, 3)
    assert np.isfinite(coords).all()
    assert report.final_energy <= report.initial_energy


def _regular_grid_points(origin: np.ndarray, axes: np.ndarray, dimensions: np.ndarray) -> np.ndarray:
    nx, ny, nz = [int(v) for v in dimensions]
    xs = np.arange(nx, dtype=np.float64)
    ys = np.arange(ny, dtype=np.float64)
    zs = np.arange(nz, dtype=np.float64)
    xg, yg, zg = np.meshgrid(xs, ys, zs, indexing="ij")
    return (
        origin[None, :]
        + xg.ravel(order="C")[:, None] * axes[0][None, :]
        + yg.ravel(order="C")[:, None] * axes[1][None, :]
        + zg.ravel(order="C")[:, None] * axes[2][None, :]
    )


def test_native_esp_regular_grid_matches_point_list_formula() -> None:
    native = _native_or_skip()
    coords = np.array([[0.0, 0.0, 0.0], [1.2, -0.4, 0.3]], dtype=np.float64)
    charges = np.array([1.0, -0.5], dtype=np.float64)
    origin = np.array([-0.5, -0.25, 0.1], dtype=np.float64)
    axes = np.array([[0.2, 0.0, 0.0], [0.01, 0.25, 0.0], [0.0, -0.02, 0.3]], dtype=np.float64)
    dimensions = np.array([4, 3, 2], dtype=np.int64)
    softening = 0.2
    dielectric = 2.0
    scale = 1.3
    points = _regular_grid_points(origin, axes, dimensions)
    actual = native.esp_point_charges_grid(coords, charges, origin, axes, dimensions, softening, dielectric, scale)
    expected = native.esp_point_charges(coords, charges, points, softening, dielectric, scale)
    assert actual.shape == (int(np.prod(dimensions)),)
    assert np.allclose(actual, expected, rtol=1e-12, atol=1e-12)


def test_esp_grid_generation_uses_native_regular_grid_when_available() -> None:
    _native_or_skip()
    from molecule_editor.core.esp_grid import EspGridOptions, evaluate_point_charge_esp_grid
    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.core.orbital_grid import GridSpec
    from molecule_editor.native import call_stats, reset_call_stats

    mol = Molecule("esp", "", [Atom("H", 0.0, 0.0, 0.0, charge=1.0), Atom("H", 1.0, 0.0, 0.0, charge=-0.5)], [])
    reset_call_stats()
    result = evaluate_point_charge_esp_grid(mol, GridSpec(spacing=0.8, padding=0.6, max_axis_points=5), EspGridOptions(charge_source="atom_charge"))
    assert result.grid.values.size == int(np.prod(result.grid.dimensions))
    stats = call_stats()
    assert stats.get("esp_point_charges_grid", {}).get("native", 0) >= 1


def test_native_gto_mo_regular_grid_matches_point_list_path() -> None:
    native = _native_or_skip()
    from molecule_editor.native.gto import evaluate_mo_grid_values_native

    basis = _small_basis()
    coeff = np.array([0.7, -0.25], dtype=np.float64)
    origin = np.array([-0.2, -0.1, 0.0], dtype=np.float64)
    axes = np.array([[0.3, 0.0, 0.0], [0.0, 0.25, 0.0], [0.0, 0.0, 0.2]], dtype=np.float64)
    dimensions = np.array([4, 3, 2], dtype=np.int64)
    points = _regular_grid_points(origin, axes, dimensions)
    actual = evaluate_mo_grid_values_native(basis, coeff, origin, axes, dimensions)
    expected = evaluate_mo_values_native(basis, coeff, points)
    assert actual is not None
    assert expected is not None
    assert actual.shape == (int(np.prod(dimensions)),)
    assert np.allclose(actual, expected, rtol=1e-12, atol=1e-12)


def test_native_gto_quadratic_regular_grid_matches_point_list_path() -> None:
    _native_or_skip()
    from molecule_editor.native.gto import evaluate_quadratic_grid_values_native

    basis = _small_basis()
    matrix = np.array([[1.0, 0.1], [0.1, 0.5]], dtype=np.float64)
    origin = np.array([-0.2, -0.1, 0.0], dtype=np.float64)
    axes = np.array([[0.3, 0.0, 0.0], [0.0, 0.25, 0.0], [0.0, 0.0, 0.2]], dtype=np.float64)
    dimensions = np.array([4, 3, 2], dtype=np.int64)
    points = _regular_grid_points(origin, axes, dimensions)
    actual = evaluate_quadratic_grid_values_native(basis, matrix, origin, axes, dimensions)
    expected = evaluate_quadratic_values_native(basis, matrix, points)
    assert actual is not None
    assert expected is not None
    assert actual.shape == (int(np.prod(dimensions)),)
    assert np.allclose(actual, expected, rtol=1e-12, atol=1e-12)


def test_mo_grid_generation_uses_native_regular_grid_when_available() -> None:
    _native_or_skip()
    from molecule_editor.core.gto_eval import evaluate_mo_grid_values
    from molecule_editor.native import call_stats, reset_call_stats

    basis = _small_basis()
    coeff = np.array([0.7, -0.25], dtype=np.float64)
    origin = np.array([-0.2, -0.1, 0.0], dtype=np.float64)
    axes = np.eye(3, dtype=np.float64) * 0.2
    dimensions = np.array([3, 3, 2], dtype=np.int64)
    reset_call_stats()
    values = evaluate_mo_grid_values(basis, coeff, origin, axes, dimensions)
    assert values.shape == (18,)
    stats = call_stats()
    assert stats.get("gto_mo_values_grid", {}).get("native", 0) >= 1


def test_density_grid_generation_uses_native_regular_grid_when_available() -> None:
    _native_or_skip()
    from molecule_editor.core.gto_eval import evaluate_quadratic_grid_values
    from molecule_editor.native import call_stats, reset_call_stats

    basis = _small_basis()
    matrix = np.array([[1.0, 0.1], [0.1, 0.5]], dtype=np.float64)
    origin = np.array([-0.2, -0.1, 0.0], dtype=np.float64)
    axes = np.eye(3, dtype=np.float64) * 0.2
    dimensions = np.array([3, 3, 2], dtype=np.int64)
    reset_call_stats()
    values = evaluate_quadratic_grid_values(basis, matrix, origin, axes, dimensions)
    assert values.shape == (18,)
    stats = call_stats()
    assert stats.get("gto_quadratic_values_grid", {}).get("native", 0) >= 1


def test_occupied_density_grid_matches_the_weighted_mo_sum() -> None:
    from molecule_editor.core.gto_eval import evaluate_mo_grid_values, evaluate_occupied_density_grid_values
    from molecule_editor.native import call_stats, reset_call_stats

    basis = _small_basis()
    coefficients = np.array([[0.7, -0.25], [0.15, 0.6]], dtype=np.float64)
    weights = np.array([1.5, -0.25], dtype=np.float64)
    origin = np.array([-0.2, -0.1, 0.0], dtype=np.float64)
    axes = np.eye(3, dtype=np.float64) * 0.2
    dimensions = np.array([3, 3, 2], dtype=np.int64)
    expected = sum(
        weight * evaluate_mo_grid_values(basis, coeff, origin, axes, dimensions) ** 2
        for coeff, weight in zip(coefficients, weights)
    )

    reset_call_stats()
    actual = evaluate_occupied_density_grid_values(basis, coefficients, weights, origin, axes, dimensions)
    assert np.allclose(actual, expected, rtol=1e-12, atol=1e-12)
    stats = call_stats()
    assert stats.get("gto_occupied_density_grid", {}).get("native", 0) + stats.get("gto_occupied_density_grid", {}).get("fallback", 0) >= 1


def test_quick_clean_aromatic_planarity_uses_native() -> None:
    _native_or_skip()
    from molecule_editor.core.geometry_cleaner import quick_clean_geometry
    from molecule_editor.native import call_stats, reset_call_stats

    atoms = []
    bonds = []
    radius = 1.39
    for idx in range(6):
        angle = 2.0 * np.pi * idx / 6.0
        z = 0.18 if idx % 2 == 0 else -0.12
        atoms.append(Atom("C", float(radius * np.cos(angle)), float(radius * np.sin(angle)), z))
    for idx in range(6):
        bonds.append(Bond(idx, (idx + 1) % 6, 4))
    mol = Molecule("benzene_like", "", atoms, bonds)
    reset_call_stats()
    coords, report = quick_clean_geometry(mol, max_iterations=4)
    assert coords.shape == (6, 3)
    assert np.isfinite(coords).all()
    assert report.final_energy <= report.initial_energy
    stats = call_stats()
    assert stats.get("quick_clean_energy_gradient", {}).get("native", 0) >= 1
    assert stats.get("quick_clean_energy_gradient", {}).get("fallback", 0) == 0


def test_native_crystal_covalent_bond_perception_matches_python_fallback() -> None:
    _native_or_skip()
    from molecule_editor.crystal.models import CrystalAtomInstance
    from molecule_editor.crystal.packing import infer_display_bonds
    from molecule_editor.native import call_stats, reset_call_stats

    instances = [
        CrystalAtomInstance(0, 0, (0, 0, 0), np.zeros(3), np.array([0.0, 0.0, 0.0]), "C", "C1"),
        CrystalAtomInstance(1, 0, (0, 0, 0), np.zeros(3), np.array([1.45, 0.0, 0.0]), "C", "C2"),
        CrystalAtomInstance(2, 0, (0, 0, 0), np.zeros(3), np.array([4.0, 0.0, 0.0]), "O", "O1"),
        CrystalAtomInstance(3, 0, (0, 0, 0), np.zeros(3), np.array([0.0, 1.0, 0.0]), "H", "H1", disorder_assembly="A", disorder_group="1"),
        CrystalAtomInstance(4, 0, (0, 0, 0), np.zeros(3), np.array([0.0, 1.7, 0.0]), "H", "H2", disorder_assembly="A", disorder_group="2"),
    ]
    reset_call_stats()
    bonds = infer_display_bonds(instances, crystal=None, use_geom_bonds=False)
    pairs = {(b.i, b.j) for b in bonds}
    assert (0, 1) in pairs
    # Same disorder assembly but different non-empty groups must be excluded.
    assert (3, 4) not in pairs
    stats = call_stats()
    assert stats.get("infer_covalent_display_bonds", {}).get("native", 0) >= 1


def test_native_component_indices_for_component_set_is_used() -> None:
    _native_or_skip()
    from molecule_editor.crystal.packing import _component_indices
    from molecule_editor.native import call_stats, reset_call_stats

    reset_call_stats()
    assert _component_indices([0, 0, 1, 2, 1, 3], {1, 3}) == [2, 4, 5]
    stats = call_stats()
    assert stats.get("component_indices_for_component_ids", {}).get("native", 0) >= 1


def test_native_hydrogen_bond_records_are_used() -> None:
    _native_or_skip()
    from molecule_editor.crystal.analysis import detect_hydrogen_bonds
    from molecule_editor.native import call_stats, reset_call_stats

    mol = Molecule(
        "hbond",
        "",
        [
            Atom("N", 0.0, 0.0, 0.0),
            Atom("H", 1.0, 0.0, 0.0),
            Atom("O", 2.55, 0.0, 0.0),
        ],
        [Bond(0, 1, 1)],
    )
    reset_call_stats()
    records = detect_hydrogen_bonds(mol, max_results=10)
    assert records
    assert records[0]["type"] == "hbond"
    assert records[0]["atoms"] == (0, 1, 2)
    assert records[0]["distance"] == pytest.approx(1.55)
    stats = call_stats()
    assert stats.get("hydrogen_bonds", {}).get("native", 0) >= 1


def test_native_halogen_bond_records_are_used() -> None:
    _native_or_skip()
    from molecule_editor.crystal.analysis import detect_halogen_bonds
    from molecule_editor.native import call_stats, reset_call_stats

    mol = Molecule(
        "xbond",
        "",
        [
            Atom("C", 0.0, 0.0, 0.0),
            Atom("Cl", 1.8, 0.0, 0.0),
            Atom("O", 4.7, 0.0, 0.0),
        ],
        [Bond(0, 1, 1)],
    )
    reset_call_stats()
    records = detect_halogen_bonds(mol, max_results=10)
    assert records
    assert records[0]["type"] == "halogen_bond"
    assert records[0]["atoms"] == (0, 1, 2)
    assert records[0]["distance"] == pytest.approx(2.9)
    stats = call_stats()
    assert stats.get("halogen_bonds", {}).get("native", 0) >= 1
